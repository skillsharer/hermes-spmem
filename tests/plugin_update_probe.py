"""Use Hermes's update decision code with deterministic remote responses."""
from pathlib import Path
from unittest.mock import Mock

from hermes_cli.plugins_provenance import Provenance, ProvenanceClass
from hermes_cli.plugins_updates import check_provenanced


def probe():
    repo = Path(__file__).resolve().parents[1]
    url = "https://github.com/skillsharer/hermes-spmem.git"
    for path in (repo, repo/"integrations"/"secure-memory-status"):
        record = dict(source=url, revision="a"*40, pinned=False)
        plugin = Provenance(name="secure-memory-status", klass=ProvenanceClass.GIT,
                            path=path, row=record)
        fetch = Mock(side_effect=AssertionError("Unexpected update feed"))
        remote = Mock(return_value="b"*40)

        def check():
            return check_provenanced(plugin, fetch=fetch, ls_remote=remote)

        assert check().update_available is True
        remote.assert_called_once_with(url)
        remote.return_value = record["revision"]
        assert check().update_available is False
        remote.side_effect = OSError("offline")
        failed = check()
        assert failed.update_available is None and "ls-remote failed" in failed.reason
        remote.reset_mock()
        record["pinned"] = True
        pinned = check()
        assert pinned.update_available is False and "pinned" in pinned.reason
        remote.assert_not_called()
        fetch.assert_not_called()
    print("Hermes Git update checks passed for changed, current, offline and pinned installs")


if __name__ == "__main__":
    probe()
