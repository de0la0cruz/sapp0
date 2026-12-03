import unittest
from audit_schedule import audit


def record(seq, hour=0, minute=0, remote=None):
    return (f'{seq:03d}-youtube-request.json', {'seq': seq, 'network': 'youtube', 'state': 'SCHEDULED',
            'receipt': {'metricool_id': remote or seq, 'scheduled_at': {'dateTime': f'2026-12-03T{hour:02d}:{minute:02d}:00', 'timezone': 'America/Detroit'}}})


class ScheduleAuditTests(unittest.TestCase):
    def test_uses_accepted_time_not_requested_time(self):
        first, second = record(1), record(2, 1)
        second[1]['payload'] = {'date': '2026-12-06T20:00:00-05:00'}
        self.assertEqual(audit([first, second])['result'], 'FINDINGS')

    def test_duplicate_remote_and_episode_are_detected(self):
        result = audit([record(1), record(1, 3)])
        self.assertTrue(any(x['issue'] == 'Shared remote ID' for x in result['findings']))
        self.assertTrue(any(x['issue'] == 'Duplicate episode/network request' for x in result['findings']))

    def test_missing_accepted_date_never_uses_payload(self):
        item = record(1)
        item[1]['receipt'].pop('scheduled_at')
        item[1]['payload'] = {'date': '2026-12-03T12:00:00-05:00'}
        self.assertEqual(audit([item])['result'], 'FINDINGS')

    def test_legacy_network_derived_and_valid_spacing(self):
        first = record(1)
        first[1].pop('network')
        result = audit([first, record(2, 2, 30)])
        self.assertEqual(result['result'], 'CHECKED_NO_FINDINGS')
        self.assertEqual(result['networks']['youtube']['minimum_gap_minutes'], 150)

    def test_half_open_rolling_day(self):
        records = []
        import datetime as dt
        start = dt.datetime(2026,12,3)
        for i in range(11):
            item = record(i+1)
            item[1]['receipt']['scheduled_at']['dateTime'] = (start+dt.timedelta(minutes=150*i)).isoformat()
            records.append(item)
        result = audit(records)
        self.assertEqual(result['result'], 'CHECKED_NO_FINDINGS')
        self.assertEqual(result['networks']['youtube']['max_accepted_slots_in_half_open_24h'], 10)


if __name__ == '__main__':
    unittest.main()
