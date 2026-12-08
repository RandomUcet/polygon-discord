import unittest
from production import blocking_findings

class ProductionAcceptanceTests(unittest.TestCase):
    def test_projection_only_allowed_while_admin(self):
        findings=[{'area':'kanály','object':'brief','issues':['send_messages','embed_links']}]
        self.assertEqual(blocking_findings({'administrator':True,'findings':findings}),[])
        self.assertEqual(blocking_findings({'administrator':False,'findings':findings}),findings)
    def test_unknown_acl_and_missing_maps_block(self):
        findings=[{'area':'soukromí','object':'cases','issues':['chybí zákaz veřejného zobrazení']},
                  {'area':'instalační mapa / role','object':'Moderator','issues':['ID již neexistuje']}]
        self.assertEqual(blocking_findings({'administrator':True,'findings':findings}),findings)
