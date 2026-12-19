import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from local_memory.credential_use import endpoint, bearer, https_status
from local_memory.service import Service
from local_memory.vault import Vault

URL = "https://example.invalid/v1/status"
KEY = "synthetic-only-bearer-173"


class CredentialTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.vault = Vault(Path(temp.name)/"private"/"vault.db","synthetic-only-password")
        self.addCleanup(self.vault.close)
        self.transport = Mock(return_value="accepted")
        self.now = 10
        self.service = Service(self.vault, 1000, clock=lambda:self.now, credential_transport=self.transport)
        self.secret = self.owner("put",namespace="alpha",kind="secret",content=KEY)["id"]
        self.op = self.owner("register_credential_operation",namespace="alpha",secret_id=self.secret,url=URL)["id"]

    def owner(self,action,**kw):
        return self.service.execute(1000,dict(action=action,**kw))

    def grant(self):
        return self.owner("grant",uid=1001,task="test",scopes=["alpha"],actions=["read","search","use_credential"],
                          credential_operation_id=self.op,ttl=10)["token"]

    def test_default_disabled_and_explicit_grant(self):
        self.service.credential_transport = None
        with self.assertRaises(PermissionError):
            self.grant()
        with self.assertRaises(ValueError):
            self.owner("grant",uid=1001,task="test",scopes=["alpha"],actions=["use_credential"])
        self.transport.assert_not_called()

    def test_once_and_no_disclosure(self):
        token = self.grant()
        req = dict(action="use_credential",token=token)
        for id_ in (self.secret,self.op):
            with self.assertRaises(PermissionError):
                self.service.execute(1001,dict(action="read",token=token,id=id_))
        self.assertEqual(self.service.execute(1001,dict(action="search",token=token,query="synthetic")),[])
        for payload in ({"url":URL},{"secret_id":self.secret},{"headers":{}},{"namespace":"other"}):
            with self.assertRaises(PermissionError):
                self.service.execute(1001,{**req,**payload})
        with self.assertRaises(PermissionError):
            self.service.execute(1002,req)
        self.assertEqual(self.service.execute(1001,req),{"status":"accepted"})
        with self.assertRaises(PermissionError):
            self.service.execute(1001,req)
        self.transport.assert_called_once_with(URL,KEY)
        audit = json.dumps(self.owner("audit"))
        for value in (KEY,URL,token):
            self.assertNotIn(value,audit)

    def test_revoke_or_rotate_before_use(self):
        token = self.grant()
        self.owner("edit",id=self.secret,content="new-token")
        with self.assertRaises(PermissionError):
            self.service.execute(1001,dict(action="use_credential",token=token))
        self.transport.assert_not_called()

    def test_revoked_operation(self):
        token = self.grant()
        self.owner("review",id=self.op,decision="revoke")
        with self.assertRaises(PermissionError):
            self.service.execute(1001,dict(action="use_credential",token=token))
        self.transport.assert_not_called()

    def test_snapshot_rechecks_secret_without_use(self):
        token = self.grant()
        request = dict(action="lease_status", token=token)
        self.assertTrue(self.service.execute(1001, request)["credential_available"])
        self.owner("review", id=self.secret, decision="revoke")
        self.assertFalse(self.service.execute(1001, request)["credential_available"])
        self.transport.assert_not_called()

    def test_expired(self):
        token = self.grant()
        self.now += 10
        with self.assertRaises(PermissionError):
            self.service.execute(1001,dict(action="use_credential",token=token))
        self.transport.assert_not_called()

    def test_exception_is_sanitized_and_consumes_grant(self):
        self.transport.side_effect = RuntimeError(KEY)
        req = dict(action="use_credential",token=self.grant())
        self.assertEqual(self.service.execute(1001,req),{"status":"unavailable"})
        with self.assertRaises(PermissionError):
            self.service.execute(1001,req)
        self.transport.assert_called_once()

    @patch("local_memory.credential_use.http.client.HTTPSConnection")
    def test_fixed_request_and_no_redirect(self,conn):
        for code,expected in [(204,"accepted"),(401,"rejected"),(403,"rejected"),(302,"unavailable"),(500,"unavailable")]:
            conn.reset_mock()
            response = conn.return_value.getresponse.return_value
            response.status = code
            self.assertEqual(https_status(URL,KEY),expected)
            self.assertEqual(conn.call_args.args,("example.invalid",443))
            self.assertTrue(conn.call_args.kwargs["context"].check_hostname)
            conn.return_value.request.assert_called_once_with("GET","/v1/status",headers={
                "Authorization":"Bearer "+KEY,"Accept":"application/json","Connection":"close"})
            response.read.assert_not_called()
            conn.return_value.close.assert_called_once()

    def test_invalid_inputs(self):
        for value in ("http://example.invalid/",URL+"?token=x",URL+"#x",URL+"\nX","https://user@host/",
                      "https://host:8443/path","https://host//other","https://host\\evil/path"):
            with self.assertRaises(ValueError):
                endpoint(value)
        for token in ("bad\r\nheader","", "a"*4097, "a b"):
            with self.assertRaises(ValueError):
                bearer(token)
