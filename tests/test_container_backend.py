import copy
import subprocess
import unittest
from unittest.mock import Mock, patch

from local_memory.container_backend import (Backend, LABEL, ROLE, local_endpoint,
    task_args, service_args, validate_service)
from local_memory.container_worker import task_environment, OWNER_UID

IMAGE = "sha256:" + "a"*64
WORKSPACE = "probe"

def service_info():
    return {"Image":IMAGE, "State":{"Running":True},
            "Config":{"User":f"{OWNER_UID}:{OWNER_UID}", "Labels":{LABEL:WORKSPACE,ROLE:"service"}},
            "HostConfig":{"NetworkMode":"none","ReadonlyRootfs":True,"Privileged":False,
                          "CapDrop":["ALL"],"CapAdd":None,"Binds":None,"Devices":[],
                          "Memory":8*1024**3,"MemorySwap":8*1024**3,
                          "PortBindings":None,"PidMode":"","IpcMode":"private",
                          "LogConfig":{"Type":"none"},"SecurityOpt":["no-new-privileges=true"]},
            "Mounts":[{"Type":"volume","Name":WORKSPACE+"-vault","Destination":"/vault","RW":True},
                      {"Type":"volume","Name":WORKSPACE+"-ipc","Destination":"/run/local-memory","RW":True}]}

class ContainerTests(unittest.TestCase):
    def test_local_only_endpoint(self):
        for endpoint in ("unix:///var/run/docker.sock","npipe:////./pipe/docker_engine"):
            self.assertEqual(local_endpoint(endpoint),endpoint)
        for endpoint in ("tcp://localhost:2375","ssh://host","npipe:////remote/pipe/docker_engine",
                         "unix:///var/../tmp/sock","https://example.com"):
            with self.assertRaises(ValueError):
                local_endpoint(endpoint)

    def test_task_isolated_and_credential_not_in_args(self):
        args = task_args(WORKSPACE,IMAGE,"probe-task",61001,30,["/usr/local/bin/python","-c","pass"])
        for flag in ("--network=none","--ipc=private","--cgroupns=private","--read-only","--cap-drop=ALL",
                     "--security-opt=no-new-privileges=true","--pull=never","--log-driver=none",
                     "--cap-add=SETUID","--cap-add=SETGID","--memory-swap=8g"):
            self.assertIn(flag,args)
        self.assertIn("type=volume,source=probe-ipc,target=/run/local-memory,volume-nocopy,readonly",args)
        self.assertFalse(any("probe-vault" in arg or "docker.sock" in arg for arg in args))
        self.assertNotIn("--privileged",args)
        self.assertEqual(args[-6:],["watchdog","61001","30","/usr/local/bin/python","-c","pass"])
        self.assertNotIn("LOCAL_MEMORY_TOKEN",task_environment())
        self.assertEqual(task_environment()["LOCAL_MEMORY_TOKEN_FILE"],"/work/memory-token")
        with self.assertRaises(ValueError):
            task_args(WORKSPACE,IMAGE,"test",OWNER_UID,30,["/bin/sh"])
        with self.assertRaises(ValueError):
            task_args(WORKSPACE,"python:latest","test",61001,30,["/bin/sh"])

    def test_service_mounts_separate_from_task(self):
        args=service_args(WORKSPACE,IMAGE)
        self.assertIn(f"{OWNER_UID}:{OWNER_UID}",args)
        self.assertIn("type=volume,source=probe-vault,target=/vault,volume-nocopy",args)
        self.assertNotIn("--cap-add=SETUID",args)

    def test_reject_unsafe_service(self):
        validate_service(service_info(),WORKSPACE,IMAGE)
        for key,value in (("NetworkMode","host"),("Privileged",True),("ReadonlyRootfs",False),
                          ("CapAdd",["SYS_ADMIN"]),("PidMode","host"),("UsernsMode","host"),
                          ("Binds",["/:/host"]),("MemorySwap",-1),("SecurityOpt",["no-new-privileges=true","seccomp=unconfined"])):
            info=service_info();info["HostConfig"][key]=value
            with self.subTest(key=key),self.assertRaises(PermissionError):
                validate_service(info,WORKSPACE,IMAGE)
        info=service_info();info["Mounts"].append({"Type":"bind","Destination":"/host"})
        with self.assertRaises(PermissionError):
            validate_service(info,WORKSPACE,IMAGE)

    @patch("local_memory.container_backend.shutil.which",return_value="/usr/bin/docker")
    def test_lease_revoked_even_on_task_failure(self,_):
        backend=Backend("unix:///var/run/docker.sock",WORKSPACE,IMAGE)
        backend.verify_service=Mock()
        backend.owner_request=Mock(side_effect=[{"token":"x"*43},{"revoked":True}])
        backend.call=Mock(side_effect=[subprocess.CompletedProcess([],0,stdout=b""),
                                        subprocess.TimeoutExpired("docker",30),
                                        subprocess.CompletedProcess([],0)])
        with self.assertRaises(subprocess.TimeoutExpired):
            backend.run(uid=61001,task="probe",scopes=["alpha"],actions=["read"],ttl=5,command=["/bin/true"])
        self.assertEqual(backend.owner_request.call_args_list[-1].args[0],
                         {"action":"revoke_lease","target_token":"x"*43})
        self.assertEqual(backend.call.call_args_list[-1].args[0][:2],["rm","-f"])
        task_call=backend.call.call_args_list[1]
        self.assertEqual(task_call.kwargs["data"],("x"*43+"\n").encode())
        self.assertNotIn("x"*43,task_call.args[0])
