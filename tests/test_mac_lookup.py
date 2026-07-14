import unittest

from tower.mac_lookup import analyze_mac, normalize_mac, parse_neighbor_entries


class MacLookupTests(unittest.TestCase):
    def test_normalize_mac_accepts_common_formats(self):
        self.assertEqual(normalize_mac('00-11-22-33-44-55'), '00:11:22:33:44:55')
        self.assertEqual(normalize_mac('001122334455'), '00:11:22:33:44:55')
        self.assertEqual(normalize_mac('00:11:22:33:44:55'), '00:11:22:33:44:55')

    def test_analyze_mac_returns_vendor_and_flags(self):
        details = analyze_mac('08:00:27:12:34:56')
        self.assertEqual(details['normalized_mac'], '08:00:27:12:34:56')
        self.assertIn('vendor', details)
        self.assertEqual(details['oui'], '08:00:27')
        self.assertFalse(details['is_multicast'])
        self.assertFalse(details['is_locally_administered'])

    def test_parse_neighbor_entries_extracts_ip_and_mac(self):
        output = '''
192.168.1.10 dev eth0 lladdr 00:11:22:33:44:55 REACHABLE
192.168.1.1 dev wlan0 lladdr aa:bb:cc:dd:ee:ff STALE
'''
        entries = parse_neighbor_entries(output)
        self.assertEqual(entries[0]['ip'], '192.168.1.10')
        self.assertEqual(entries[0]['mac'], '00:11:22:33:44:55')


if __name__ == '__main__':
    unittest.main()
