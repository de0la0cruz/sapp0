import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
import metricool_capacity as capacity


class Capacity(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        (self.root/'var').mkdir(); (self.root/'social/metricool').mkdir(parents=True)
        self.now=dt.datetime.fromisoformat('2026-12-03T17:00:00-05:00')
        self.rows=[]; self.save()

    def tearDown(self): self.tmp.cleanup()

    def save(self): (self.root/'var/distribution.json').write_text(json.dumps(self.rows))

    def row(self, number, state='SCHEDULED', period='2026-12'):
        return {'seq':number,'edition':'video','platform':'Instagram · Edgar','metricool_id':number,
                'state':state,'scheduled_at':{'dateTime':period+'-04T10:00:00','timezone':'America/Detroit'},
                'last_observed_at':'2026-12-03T16:00:00-05:00'}

    def observe(self, used=10, allowance=20, now=None):
        now=now or self.now
        value={'brand_id':'7769084','user_id':'6074262','observed_at':now.isoformat(),
               'method':'Operator-observed planner counter','url':'https://app.metricool.com/planner/calendar',
               'exact_statement':f'{used} of {allowance}', 'used':used,'monthly_allowance':allowance}
        path=self.root/('evidence-'+now.strftime('%Y%m%d%H%M%S')+'.json'); path.write_text(json.dumps(value))
        capacity.record(self.root,path,now=now)
        return path

    def test_december_schedules_are_reservations_not_provider_usage(self):
        self.rows=[self.row(n) for n in range(1,166)]; self.save(); self.observe()
        result=capacity.assess(self.root,now=self.now)
        self.assertEqual(result['provider_reported_used'],10)
        self.assertEqual(result['accepted_pending_in_month'],165)
        self.assertEqual(result['pending_excess_over_remaining'],155)
        self.assertEqual(result['admissible_new_placements'],0)
        self.assertEqual(result['next_calendar_reset_date'],'2027-01-01')

    def test_rollover_requires_fresh_evidence_then_resumes_only_remaining_capacity(self):
        self.rows=[self.row(1),self.row(2,period='2027-01')]; self.save(); self.observe()
        january=dt.datetime.fromisoformat('2027-01-01T10:00:00-05:00')
        self.assertEqual(capacity.assess(self.root,now=january)['state'],'HOLD')
        self.observe(used=17,now=january)
        result=capacity.assess(self.root,now=january)
        self.assertEqual(result['accepted_pending_in_month'],1)
        self.assertEqual(result['admissible_new_placements'],2)
        self.rows.extend([self.row(3,period='2027-01'),self.row(4,period='2027-01')]); self.save()
        self.assertEqual(capacity.assess(self.root,now=january)['admissible_new_placements'],0)

    def test_baseline_live_not_double_counted_new_live_reserved(self):
        self.rows=[self.row(1,'LIVE')]; self.save(); self.observe()
        self.assertEqual(capacity.assess(self.root,now=self.now)['conservative_used'],10)
        self.rows.append(self.row(2,'LIVE')); self.save()
        result=capacity.assess(self.root,now=self.now)
        self.assertEqual(result['known_live_after_observation'],1)
        self.assertEqual(result['conservative_used'],11)

    def test_native_and_draft_excluded_unknown_submit_reserved(self):
        self.rows=[self.row(1,'DRAFT · MEDIA TRANSPORT TEST'),{'seq':2,'edition':'video','platform':'Facebook','state':'LIVE'}]
        self.save(); self.observe(used=18)
        p=self.root/'social/metricool/003-instagram-request.json'
        p.write_text(json.dumps({'state':'ATTEMPTED','payload':{'date':self.now.isoformat(),'info':'{}'}}))
        result=capacity.assess(self.root,now=self.now)
        self.assertEqual(result['accepted_pending_in_month'],0)
        self.assertEqual(result['unresolved_attempt_reservations'],1)
        self.assertEqual(result['admissible_new_placements'],1)

    def test_stale_or_changed_evidence_fails_closed(self):
        path=self.observe()
        self.assertEqual(capacity.assess(self.root,now=self.now+dt.timedelta(hours=25))['state'],'HOLD')
        path.write_text('{}')
        self.assertIn('hash changed',capacity.assess(self.root,now=self.now)['reason'])

    def test_target_month_is_independently_gated(self):
        self.observe()
        self.assertEqual(capacity.assess(self.root,now=self.now)['state'],'AVAILABLE')
        target=dt.datetime.fromisoformat('2027-01-01T10:00:00-05:00')
        self.assertEqual(capacity.assess(self.root,target=target,now=self.now)['state'],'HOLD')


if __name__=='__main__':unittest.main()
