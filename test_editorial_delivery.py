import unittest
from types import SimpleNamespace
from datetime import datetime,timezone
import discord
from editorial_delivery import matches,receipt_footer
class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.r={'id':5,'service':'brief','revision':2,'created':100}
        self.e=discord.Embed(title='Nadpis',description='Text',color=0xE6C57C).set_author(name='POLYGON / Brief')
        self.e.add_field(name='Zdroj',value='https://example.org/',inline=False)
        self.e.set_footer(text=receipt_footer(self.r))
        self.m=SimpleNamespace(id=1,channel=SimpleNamespace(id=2),guild=SimpleNamespace(id=3),author=SimpleNamespace(id=4),webhook_id=None,content='',attachments=[],components=[],embeds=[self.e.copy()],created_at=datetime.fromtimestamp(200,timezone.utc))
    def check(self):return matches(self.m,self.r,self.e,4,3,2,1)
    def test_exact_delivery(self):self.assertTrue(self.check())
    def test_wrong_revision(self):
        self.m.embeds[0].set_footer(text='POLYGON / Polygon Brief / článek #5 / revize 1')
        self.assertFalse(self.check())
    def test_foreign_or_modified_message(self):
        self.m.webhook_id=99;self.assertFalse(self.check());self.m.webhook_id=None
        self.m.embeds[0].description='Jiný text';self.assertFalse(self.check())
    def test_wrong_channel_or_author(self):
        self.m.channel.id=99;self.assertFalse(self.check());self.m.channel.id=2
        self.m.author.id=99;self.assertFalse(self.check())
    def test_legacy_polygon_and_service_label_receipts_remain_valid(self):
        for old_footer in (
            'POLYGON / Polygon Brief / článek #5 / revize 2',
            'CYLAB / Polygon Brief / článek #5 / revize 2',
            'CYLAB / Observatory / článek #5 / revize 2',
        ):
            self.m.embeds[0].set_footer(text=old_footer)
            self.assertTrue(self.check(),old_footer)
        r1={'id':5,'service':'news','revision':1,'created':100}
        e1=discord.Embed(title='Oznámení',description='Obsah',color=0xE15C19).set_author(name='CYLAB / Bulletin')
        e1.set_footer(text='POLYGON / Bulletin / článek #5')
        m1=SimpleNamespace(id=1,channel=SimpleNamespace(id=2),guild=SimpleNamespace(id=3),author=SimpleNamespace(id=4),webhook_id=None,content='',attachments=[],components=[],embeds=[e1.copy()],created_at=datetime.fromtimestamp(200,timezone.utc))
        self.assertTrue(matches(m1,r1,e1,4,3,2,1))
