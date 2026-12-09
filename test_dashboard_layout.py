import unittest
import discord
from navigator_ui import dashboard_layout

class DashboardLayoutTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_layout_and_controls(self):
        e=discord.Embed(title='CYLAB | Můj CYLAB',description='Osobní prostor',color=0xE15C19)
        e.add_field(name='Studium',value='2 dokončené kurzy')
        select=discord.ui.Select(options=[discord.SelectOption(label='Přehled',value='start')])
        button=discord.ui.Button(label='Obnovit')
        v=dashboard_layout(e,select,[button])
        self.assertIsInstance(v,discord.ui.LayoutView)
        data=v.to_components()
        self.assertEqual(len(data),1)
        self.assertEqual(data[0]['type'],17)
        children=data[0]['components']
        self.assertEqual(children[1]['type'],1)
        self.assertEqual(children[-1]['components'][0]['label'],'Obnovit')
        self.assertIn('2 dokončené kurzy',str(data))
