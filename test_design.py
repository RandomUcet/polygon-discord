import unittest
from types import SimpleNamespace
import discord
from design import embed,footer,PALETTE,command_index,command_links,validate_embed
from navigator import SECTIONS
class DesignTests(unittest.TestCase):
    def test_existing_footer_identity(self):
        from design import footer_matches,legacy_footer
        self.assertEqual(footer('COMMUNITY SERVICES / 01'),'CYLAB  /  COMMUNITY SERVICES / 01  •  Technologie patří všem.')
        self.assertTrue(footer_matches(legacy_footer('COMMUNITY SERVICES / 01'),'COMMUNITY SERVICES / 01'))
        self.assertFalse(footer_matches('POLYGON / custom','COMMUNITY SERVICES / 01'))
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

    def test_panel_results_not_false_readiness(self):
        from design import panel_lines,panels_complete,PANEL_NAMES
        self.assertFalse(panels_complete({}))
        self.assertIn('Dosud neověřeno',panel_lines({}))
        rows={k:'updated' for k in PANEL_NAMES}
        self.assertTrue(panels_complete(rows))
        rows['ideas']='custom-components-preserved';rows['events']='timeout'
        self.assertFalse(panels_complete(rows))
        self.assertIn('Vlastní ovládání zachováno',panel_lines(rows))
        self.assertIn('časový limit',panel_lines(rows))
        self.assertLessEqual(len(panel_lines(rows)),1024)
    def test_panel_unknown_result_is_not_success(self):
        from design import panel_lines,panels_complete
        self.assertFalse(panels_complete({'desk':'unknown-private-result'}))
        self.assertNotIn('unknown-private-result',panel_lines({'desk':'unknown-private-result'}))
    def test_semantic_helpers_and_sanitization(self):
        from design import safe_text,status_badge,empty_embed,error_embed
        self.assertNotIn('<',safe_text('<@123> **bold**'))
        self.assertIn('Aktivní',status_badge('ok','10 ms'))
        ee=empty_embed('Prázdné','Nic tu není.','**/polygon**',command_ids={'polygon':42})
        self.assertIn('</polygon:42>',str(ee.to_dict()))
        err=error_embed('Chyba','Nepodařilo se.','**/stav**',command_ids={'stav':7})
        self.assertIn('</stav:7>',str(err.to_dict()))
