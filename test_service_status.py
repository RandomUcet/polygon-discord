import unittest
from datetime import datetime,timezone
import discord
from design import PANEL_NAMES
from service_status import status_layout

class ServiceStatusTests(unittest.IsolatedAsyncioTestCase):
    async def test_panel_is_not_service_status(self):
        v=status_layout(version='3.0.1-rc.1',ready=True,latency=.117,installed=True,
            health='Operational',results={k:'already-current' for k in PANEL_NAMES},
            checked_at=datetime(2026,12,9,tzinfo=timezone.utc),lab_enabled=False,
            verification_enabled=False,gate_enabled=False,observatory_enabled=True,members=3,online=2)
        text='\n'.join(x.content for x in v.walk_children() if isinstance(x,discord.ui.TextDisplay))
        self.assertIn(f'{len(PANEL_NAMES)}/{len(PANEL_NAMES)} ověřeno',text)
        self.assertIn('Open Lab — Pozastaveno',text)
        self.assertIn('Příkazová brána — Vypnuto',text)
        self.assertIn('117 ms',text)
        self.assertIn('3.0.1-rc.1',text)
        self.assertLessEqual(v.total_children_count,40)
    async def test_missing_values_never_claim_success(self):
        v=status_layout(version='3.0.1-rc.1',ready=False,latency=float('nan'),installed=False,
            health=None,results={},checked_at=None,lab_enabled=False,
            verification_enabled=False,gate_enabled=False,observatory_enabled=False)
        text='\n'.join(x.content for x in v.walk_children() if isinstance(x,discord.ui.TextDisplay))
        self.assertIn('0/',text)
        self.assertIn('Dosud neověřeno',text)
        self.assertNotIn('Připojeno ·',text)
        self.assertIn('— / —',text)
