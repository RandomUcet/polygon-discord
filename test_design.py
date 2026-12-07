import unittest
from types import SimpleNamespace
import discord
from design import embed,footer,PALETTE,command_index,command_links,validate_embed
from navigator import SECTIONS
class DesignTests(unittest.TestCase):
    def test_existing_footer_identity(self):
        self.assertEqual(footer('COMMUNITY SERVICES / 01'),'POLYGON  /  COMMUNITY SERVICES / 01  •  Technologie patří všem.')
    def test_palette(self):
        self.assertTrue(all(s.color in PALETTE for s in SECTIONS.values()))
        self.assertIn(embed('Test','Text').color.value,PALETTE)
    def test_index_only_synced_paths(self):
        T=discord.AppCommandOptionType
        opt=lambda name,type,options=():SimpleNamespace(name=name,type=type,options=options)
        cmd=lambda name,id,options=(),type=discord.AppCommandType.chat_input:SimpleNamespace(name=name,id=id,options=options,type=type)
        idx=command_index([cmd('zacni',1),cmd('system',2,[opt('audit',T.subcommand),opt('nested',T.subcommand_group,[opt('item',T.subcommand)])]),cmd('user',3,type=discord.AppCommandType.user)])
        self.assertEqual(idx,{'zacni':1,'system audit':2,'system nested item':2})
        self.assertEqual(command_links('**/zacni** · **/system audit** · **/system missing**',idx),'</zacni:1> · </system audit:2> · **/system missing**')
    def test_fallback_does_not_invent_id(self):
        self.assertEqual(command_links('**/role**',{'role':'123'}),'**/role**')
        self.assertEqual(command_links('**/role**',{}),'**/role**')
    def test_limits(self):
        e=embed('Valid','Text');e.add_field(name='Name',value='Value')
        self.assertIs(validate_embed(e),e)
        e.add_field(name='Name',value='x'*1025)
        with self.assertRaises(ValueError):validate_embed(e)
    def test_total_limit(self):
        e=embed('Valid','x'*4000)
        for _ in range(3):e.add_field(name='Name',value='x'*1000)
        with self.assertRaises(ValueError):validate_embed(e)
