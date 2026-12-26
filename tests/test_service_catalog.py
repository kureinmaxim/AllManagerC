"""Pure rules behind the service cards: prices, dates, types and features."""
from datetime import date
from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import service_catalog as catalog


class ServiceCatalogTests(unittest.TestCase):
    def test_yearly_cost_follows_billing_cycle(self):
        for cycle, expected in [('weekly', 10400), ('monthly', 2400), ('quarterly', 800), ('yearly', 200)]:
            self.assertEqual(catalog.yearly_cost({'cost_monthly': 200, 'billing_cycle': cycle}), expected)
        self.assertEqual(catalog.yearly_cost(None), 0)

    def test_money_uses_its_own_currency_sign(self):
        self.assertEqual([catalog.format_money(20, c) for c in ('USD', 'EUR', 'GBP', 'RUB', 'CHF', None)],
                         ['$20.00', '€20.00', '£20.00', '20.00 ₽', '20.00 CHF', '$20.00'])

    def test_payment_state(self):
        today = date(2026, 12, 26)

        def state(due, status='active'):
            return catalog.payment_state({'status': status, 'subscription': {'next_payment_date': due}}, today)

        self.assertEqual(state('2026-12-25'), 'overdue')
        self.assertEqual(state('2026-12-26'), 'soon')
        self.assertEqual(state('2027-01-02'), 'soon')
        self.assertEqual(state('2027-01-03'), '')
        self.assertEqual(state('2026-12-25', 'cancelled'), '')
        self.assertEqual(state('0002-01-01'), '')
        self.assertEqual(catalog.payment_state({}, today), '')

    def test_features_have_one_spelling(self):
        self.assertEqual(catalog.normalize_features('chat, Chat ,  long   context,,API', ['Chat', 'Long context']),
                         ['Chat', 'Long context', 'API'])
        self.assertEqual(catalog.known_features([{'features': ['chat']}, {'features': 'Chat, api'}, {}]), ['api', 'chat'])

    def test_custom_types_extend_builtin_ones(self):
        types = catalog.known_types(catalog.DEFAULT_SCHEMA, [{'service_type': 'Переводчик'}, {'service_type': 'ai chatbot'}, {}])
        self.assertEqual(types, catalog.DEFAULT_SCHEMA['service_types'] + ['Переводчик'])

    def test_shipped_schema_matches_defaults_and_labels(self):
        shipped = json.loads((ROOT / 'ai_services_schema.json').read_text(encoding='utf-8'))
        self.assertEqual(shipped, catalog.DEFAULT_SCHEMA)
        self.assertEqual(set(shipped['service_types']), set(catalog.TYPE_LABELS))
        for language in ('en', 'zh'):
            translations = json.loads((ROOT / 'translations' / f'{language}.json').read_text(encoding='utf-8'))
            for labels in (catalog.TYPE_LABELS, catalog.STATUS_LABELS, catalog.CYCLE_LABELS):
                for text in labels.values():
                    self.assertTrue(translations.get(text), text)


if __name__ == '__main__':
    unittest.main()
