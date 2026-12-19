"""Policy enforcement independent of model output; single-threaded transactions."""
from __future__ import annotations

from dataclasses import dataclass, replace
import re
import math
import secrets
import time

from .vault import Vault
from .credential_use import endpoint, bearer

KINDS = {"fact", "skill", "document", "secret", "evidence"}
MAX_CONTENT = 64_000


def valid_principal(value):
    if type(value) is int:
        return 0 <= value <= 2**32-1
    return isinstance(value, str) and len(value) <= 184 and bool(re.fullmatch(r"S-1-(?:0|[1-9][0-9]*)(?:-(?:0|[1-9][0-9]*)){1,15}", value))


def string(value, maximum=128):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError("Invalid string")
    return value


def namespace(value):
    value = string(value)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", value):
        raise ValueError("Invalid namespace")
    return value


@dataclass(frozen=True)
class Lease:
    uid: int | str
    task: str
    scopes: frozenset[str]
    actions: frozenset[str]
    expires: float
    result_id: str | None = None
    credential_operation_id: str | None = None
    credential_used: bool = False


class Service:
    def __init__(self, vault: Vault, owner_uid: int | str, *, clock=time.monotonic, credential_transport=None):
        if not valid_principal(owner_uid):
            raise ValueError("Invalid owner principal")
        self.vault, self.owner_uid, self.clock = vault, owner_uid, clock
        self.instance = secrets.token_urlsafe(32)
        self.leases: dict[str, Lease] = {}
        self.credential_transport = credential_transport

    def _lease(self, uid, request, action):
        token = string(request.get("token"))
        lease = self.leases.get(token)
        if not lease or lease.uid != uid or self.clock() >= lease.expires or (action is not None and action not in lease.actions):
            raise PermissionError("Denied")
        return lease

    def _record(self, id_):
        obj = self.vault.get(string(id_))
        if not obj or obj.get("type") != "record":
            raise PermissionError("Denied")
        return obj

    @staticmethod
    def _visible(obj, lease):
        return (obj["type"] == "record" and obj["namespace"] in lease.scopes
                and obj["status"] == "active" and obj["kind"] not in {"secret", "evidence", "result", "credential_operation"})

    @staticmethod
    def _view(id_, obj):
        return {"id": id_, **obj}

    def _insert(self, request, *, owner, uid):
        kind = string(request.get("kind"))
        if kind not in KINDS:
            raise ValueError("Invalid kind")
        obj = {"type": "record", "namespace": namespace(request.get("namespace")),
               "kind": kind, "content": string(request.get("content"), MAX_CONTENT),
               "status": "active" if owner else "proposed",
               "origin": "owner" if owner else "agent", "origin_uid": uid,
               "authority": "instruction" if owner and kind in {"skill", "document"} else "evidence",
               "version": 1, "created": time.time()}
        return self._view(self.vault.insert(obj), obj)

    def _credential_operation(self, id_):
        operation = self._record(id_)
        if operation["kind"] != "credential_operation" or operation["status"] != "active" or operation["origin"] != "owner":
            raise PermissionError("Denied")
        secret = self._record(operation["secret_id"])
        if secret["kind"] != "secret" or secret["status"] != "active" or secret["origin"] != "owner":
            raise PermissionError("Denied")
        endpoint(operation["url"])
        bearer(secret["content"])
        return operation, secret

    def _use_credential(self, uid, req, lease):
        # This path commits audit before external side effect, not within the
        # generic request transaction. Never retry a possibly completed request.
        if set(req) != {"action", "token"} or lease.credential_used or not lease.credential_operation_id or self.credential_transport is None:
            raise PermissionError("Denied")
        operation, secret = self._credential_operation(lease.credential_operation_id)
        self.leases[req["token"]] = replace(lease, credential_used=True)
        with self.vault.db:
            self.vault.insert({"type":"audit","action":"use_credential","uid":uid,"task":lease.task,
                "outcome":"attempt","ids":[lease.credential_operation_id],"time":time.time()})
        try:
            status = self.credential_transport(operation["url"], secret["content"])
            if status not in ("accepted", "rejected", "unavailable"):
                status = "unavailable"
        except Exception:
            # No exception, credential, destination, response body or headers leave the service.
            status = "unavailable"
        with self.vault.db:
            self.vault.insert({"type":"audit","action":"use_credential","uid":uid,"task":lease.task,
                "outcome":status,"ids":[lease.credential_operation_id],"time":time.time()})
        return {"status":status}

    def _dispatch(self, uid, req):
        action = string(req.get("action"))
        if "editor_instance" in req and (uid != self.owner_uid or req["editor_instance"] != self.instance):
            raise PermissionError("Editor session changed")
        if action in {"editor_info", "editor_list", "grant", "revoke_lease", "put", "review", "edit", "inspect", "list", "audit", "register_credential_operation"}:
            if uid != self.owner_uid:
                raise PermissionError("Denied")
            if action == "editor_info":
                return {"instance": self.instance, "path": self.vault.db.execute("PRAGMA database_list").fetchone()[2]}
            if action == "register_credential_operation":
                if set(req) != {"action", "namespace", "secret_id", "url"}:
                    raise ValueError("Invalid operation")
                secret = self._record(req["secret_id"])
                if secret["kind"] != "secret" or secret["status"] != "active" or secret["origin"] != "owner":
                    raise PermissionError("Denied")
                bearer(secret["content"])
                endpoint(req["url"])
                obj = {"type":"record", "kind":"credential_operation", "namespace":namespace(req["namespace"]),
                       "content":"", "status":"active", "origin":"owner", "origin_uid":uid,
                       "authority":"evidence", "version":1, "created":time.time(),
                       "secret_id":req["secret_id"], "url":req["url"]}
                return {"id":self.vault.insert(obj)}
            if action == "grant":
                if "principal" in req and "uid" in req:
                    raise ValueError("Specify one principal")
                target = req.get("principal", req.get("uid"))
                ttl = req.get("ttl", 300)
                scopes, actions = req.get("scopes"), req.get("actions")
                if (not valid_principal(target) or type(target) is not type(self.owner_uid) or target in (0, "S-1-5-18", self.owner_uid)
                        or type(ttl) is not int or not 1 <= ttl <= 3600
                        or not isinstance(scopes, list) or not 1 <= len(scopes) <= 64
                        or not isinstance(actions, list) or not actions
                        or any(a not in ("search", "read", "propose", "deliver", "use_credential") for a in actions)):
                    raise ValueError("Invalid lease")
                task = string(req.get("task"))
                scopes = frozenset(map(namespace, scopes))
                result_scope = req.get("result_namespace")
                if ("deliver" in actions) != (result_scope is not None):
                    raise ValueError("Delivery requires an explicit owner-selected result namespace")
                if result_scope is not None:
                    result_scope = namespace(result_scope)
                operation_id = req.get("credential_operation_id")
                if ("use_credential" in actions) != (operation_id is not None):
                    raise ValueError("Explicit credential operation required")
                if operation_id is not None:
                    if self.credential_transport is None:
                        raise PermissionError("Credential use disabled")
                    self._credential_operation(operation_id)
                # Remove expired capabilities; never persist bearer tokens.
                self.leases = {k: v for k, v in self.leases.items() if v.expires > self.clock()}
                if any(lease.uid == target for lease in self.leases.values()):
                    raise PermissionError("Task identity already leased")
                if len(self.leases) >= 1024:
                    raise ValueError("Lease limit")
                token = secrets.token_urlsafe(32)
                result_id = None
                if result_scope is not None:
                    # Preallocated receipt survives task failure/restart; not readable or activatable by tasks.
                    result_id = self.vault.insert({"type": "record", "kind": "result", "namespace": result_scope,
                        "content": "", "status": "pending", "origin": "agent", "origin_uid": target,
                        "authority": "evidence", "version": 1, "created": time.time(), "task": task})
                self.leases[token] = Lease(target, task, scopes, frozenset(actions), self.clock() + ttl, result_id, operation_id)
                response = {"token": token, "ttl": ttl}
                if result_id:
                    response["result_id"] = result_id
                return response
            if action == "revoke_lease":
                return {"revoked": self.leases.pop(string(req.get("target_token")), None) is not None}
            if action == "put":
                return self._insert(req, owner=True, uid=uid)
            if action in {"list", "audit", "editor_list"}:
                kind = "audit" if action == "audit" else "record"
                # Bounded page, owner only. Cursor is an opaque SQLite object id.
                after = req.get("after", "")
                if not isinstance(after, str):
                    raise ValueError("Invalid cursor")
                rows = []
                for id_, obj in self.vault.objects():
                    if id_ > after and obj["type"] == kind:
                        if action == "editor_list":
                            if obj["kind"] not in {"fact", "skill", "document"}:
                                continue
                            rows.append({"id": id_, **{k: obj[k] for k in
                                         ("namespace", "kind", "status", "version", "origin")}})
                        else:
                            rows.append(self._view(id_, obj))
                return sorted(rows, key=lambda x: x["id"])[:20]
            id_ = string(req.get("id"))
            obj = self._record(id_)
            if "editor_instance" in req:
                if obj["kind"] not in {"fact", "skill", "document"}:
                    raise PermissionError("Unsupported editor kind")
                if action == "review" and req.get("expected_status") != obj["status"]:
                    raise PermissionError("Record changed")
            if action == "inspect":
                return self._view(id_, obj)
            if obj["kind"] == "result":
                raise PermissionError("Result receipts are immutable owner-visible evidence")
            if obj["kind"] == "credential_operation" and (action != "review" or req.get("decision") != "revoke"):
                raise PermissionError("Credential operations must be replaced explicitly")
            if action == "review":
                decision = req.get("decision")
                if decision == "activate" and obj["status"] == "proposed":
                    obj["status"] = "active"
                    # Origin is immutable. Explicit owner approval, not agent-supplied authority.
                    obj["authority"] = "instruction" if obj["kind"] in {"skill", "document"} else "evidence"
                    obj["reviewed_by"] = uid
                elif decision == "revoke":
                    obj["status"] = "revoked"
                else:
                    raise ValueError("Invalid state transition")
            else:
                # Preserve prior revision as revoked history, not agent-readable.
                if obj["status"] != "active":
                    raise ValueError("Only active records can be edited")
                updated = {**obj, "content": string(req.get("content"), MAX_CONTENT),
                           "version": obj["version"] + 1, "previous_id": id_, "edited_by": uid}
                obj["status"] = "revoked"
                self.vault.replace(id_, obj)
                return self._view(self.vault.insert(updated), updated)
            self.vault.replace(id_, obj)
            return self._view(id_, obj)
        if action == "release_lease":
            if set(req) != {"action", "token"}:
                raise ValueError("Unexpected release arguments")
            self._lease(uid, req, None)
            del self.leases[req["token"]]
            return {"released": True}
        if action == "lease_status":
            lease = self._lease(uid, req, None)
            status = {"scopes": sorted(lease.scopes), "actions": sorted(lease.actions),
                      "remaining_seconds": max(0, math.ceil(lease.expires - self.clock()))}
            if lease.result_id:
                status["result_id"] = lease.result_id
            if lease.credential_operation_id:
                available = not lease.credential_used and self.credential_transport is not None
                if available:
                    try:
                        self._credential_operation(lease.credential_operation_id)
                    except (ValueError, PermissionError):
                        available = False
                status["credential_available"] = available
            return status
        if action not in {"search", "read", "propose", "deliver"}:
            raise PermissionError("Denied")
        lease = self._lease(uid, req, action)
        if action == "deliver":
            if set(req) != {"action", "token", "content"} or not lease.result_id:
                raise PermissionError("Denied")
            content = string(req.get("content"), MAX_CONTENT)
            # Reject unpaired Unicode surrogates and enforce transport-compatible content.
            content.encode("utf-8")
            obj = self._record(lease.result_id)
            if obj["kind"] != "result":
                raise PermissionError("Denied")
            if obj["status"] == "delivered":
                if obj["content"] != content:
                    raise PermissionError("Result already delivered")
            elif obj["status"] == "pending":
                obj.update(content=content, status="delivered", delivered=time.time())
                self.vault.replace(lease.result_id, obj)
            else:
                raise PermissionError("Denied")
            return {"id": lease.result_id, "status": "delivered"}
        if action == "propose":
            if namespace(req.get("namespace")) not in lease.scopes:
                raise PermissionError("Denied")
            return {"id": self._insert(req, owner=False, uid=uid)["id"]}
        if action == "read":
            id_ = string(req.get("id"))
            obj = self._record(id_)
            if not self._visible(obj, lease):
                raise PermissionError("Denied")
            return self._view(id_, obj)
        query = string(req.get("query"), 2048)
        limit = req.get("limit", 5)
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("Invalid limit")
        tokens = set(re.findall(r"\w+", query.casefold()))
        hits = []
        # All stored labels are encrypted. Decrypt inside service, authorize before scoring.
        for id_, obj in self.vault.objects():
            if self._visible(obj, lease):
                score = len(tokens & set(re.findall(r"\w+", obj["content"].casefold())))
                if score:
                    hits.append((score, id_, obj))
        return [self._view(id_, obj) for _, id_, obj in sorted(hits, key=lambda x: (-x[0], x[1]))[:limit]]

    def execute(self, uid: int | str, request: dict):
        if not valid_principal(uid) or type(uid) is not type(self.owner_uid):
            raise PermissionError("Invalid authenticated principal")
        if not isinstance(request, dict):
            raise ValueError("Invalid request")
        # No content, token, or query in audit. Results released only after commit.
        action = request.get("action")
        action = action if action in ("editor_info", "editor_list", "grant", "revoke_lease", "put", "review", "edit", "inspect", "list",
                                       "audit", "search", "read", "propose", "deliver", "lease_status", "release_lease", "register_credential_operation", "use_credential") else "unknown"
        token = request.get("token")
        lease = self.leases.get(token) if isinstance(token, str) else None
        task = lease.task if lease and lease.uid == uid else None
        try:
            if action == "use_credential":
                return self._use_credential(uid, request, self._lease(uid, request, action))
            with self.vault.db:
                result = self._dispatch(uid, request)
                ids = ([item["id"] for item in result] if isinstance(result, list) else
                       [result["id"]] if isinstance(result, dict) and "id" in result else
                       [result["result_id"]] if isinstance(result, dict) and action == "grant" and "result_id" in result else [])
                self.vault.insert({"type": "audit", "action": action, "uid": uid,
                                   "outcome": "allow", "ids": ids, "task": task, "time": time.time()})
            return result
        except (PermissionError, ValueError):
            with self.vault.db:
                self.vault.insert({"type": "audit", "action": action, "uid": uid,
                                   "outcome": "deny", "task": task, "time": time.time()})
            raise
