import unittest
from core.phone_reconnect import device_list, parse_identity, discovered_services, select_service, serial_candidates

class RememberedPhoneTests(unittest.TestCase):
    def test_authorized_only(self):
        self.assertEqual(device_list("List of devices attached\nabc device\nbad unauthorized\nold offline\n"),["abc"])
    def test_port_change(self):
        services=discovered_services("adb-ABC123-new _adb-tls-connect._tcp. 192.168.43.1:47111\nadb-ABC123-pair _adb-tls-pairing._tcp. 192.168.43.1:33455\nadb-OTHER-xyz _adb-tls-connect._tcp. 192.168.43.2:44111")
        self.assertEqual(select_service(services,"ABC123","adb-ABC123-old","192.168.43.1:12345"),"192.168.43.1:47111")
        self.assertEqual(select_service(services,"UNKNOWN","",""),"")
    def test_no_other_device(self):
        self.assertEqual(serial_candidates(["OTHER"],{"identity":"ABC123","serial":"ABC123","endpoint":"","service":""}),[])
    def test_mdns_serial(self):
        self.assertEqual(serial_candidates(["adb-ABC123-new._adb-tls-connect._tcp."],{"identity":"ABC123"}),["adb-ABC123-new._adb-tls-connect._tcp."])
    def test_identity(self):
        self.assertEqual(parse_identity("ABC123\n"),"ABC123")
        self.assertEqual(parse_identity("unknown\n"),"")
    def test_ambiguous_service(self):
        self.assertEqual(select_service([("adb-ABC123-a","192.168.1.1:1111"),("adb-ABC123-b","192.168.1.1:2222")],"ABC123",""),"")

if __name__=="__main__":
    unittest.main()
