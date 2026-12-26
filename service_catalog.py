"""Presentation rules for service cards: types, features, prices and payment dates.

Pure functions without Flask, so the card, the editor and the tests share one source.
"""
from datetime import date, timedelta

DEFAULT_SCHEMA = {
    'service_types': [
        'AI Chatbot', 'AI Development Tool', 'AI Writing Assistant', 'AI Image Generator',
        'AI Video Generator', 'AI Audio & Music', 'AI Search', 'Media Platform',
        'Professional Network', 'Cloud Service', 'Productivity Tool',
    ],
    'supported_currencies': ['USD', 'EUR', 'RUB', 'GBP'],
    'billing_cycles': ['weekly', 'monthly', 'quarterly', 'yearly'],
    'status_options': ['active', 'inactive', 'trial', 'expired', 'cancelled'],
}

# Stored value -> Russian source string of the UI catalogs. User-defined types are shown as typed.
TYPE_LABELS = {
    'AI Chatbot': 'Чат-бот',
    'AI Development Tool': 'Разработка с ИИ',
    'AI Writing Assistant': 'Тексты с ИИ',
    'AI Image Generator': 'Генерация изображений',
    'AI Video Generator': 'Генерация видео',
    'AI Audio & Music': 'Голос и музыка',
    'AI Search': 'Поиск с ИИ',
    'Media Platform': 'Медиаплатформа',
    'Professional Network': 'Профессиональная сеть',
    'Cloud Service': 'Облачный сервис',
    'Productivity Tool': 'Продуктивность',
}
STATUS_LABELS = {
    'active': 'Активен',
    'inactive': 'Неактивен',
    'trial': 'Пробная версия',
    'expired': 'Истёк',
    'cancelled': 'Отменён',
}
CYCLE_LABELS = {'weekly': 'неделя', 'monthly': 'месяц', 'quarterly': 'квартал', 'yearly': 'год'}
PAYMENTS_PER_YEAR = {'weekly': 52, 'monthly': 12, 'quarterly': 4, 'yearly': 1}
CURRENCY_FORMAT = {'USD': '${}', 'EUR': '€{}', 'GBP': '£{}', 'RUB': '{} ₽'}
FEATURE_SUGGESTIONS = ['Chat', 'Code', 'Images', 'Video', 'Audio', 'Search', 'API', 'Agents', 'Long context']
PAYMENT_SOON_DAYS = 7


def _text(value):
    return ' '.join(str(value or '').split())


def _amount(subscription):
    try:
        return float((subscription or {}).get('cost_monthly') or 0)
    except (TypeError, ValueError):
        return 0.0


def format_money(amount, currency):
    """Price with the sign of its own currency, e.g. €20.00 or 1500.00 ₽."""
    code = currency or 'USD'
    return CURRENCY_FORMAT.get(code, '{} ' + code.replace('{', '').replace('}', '')).format(f'{float(amount or 0):.2f}')


def yearly_cost(subscription):
    """The stored amount is charged once per billing cycle (the key name is historical)."""
    cycle = (subscription or {}).get('billing_cycle') or 'monthly'
    return _amount(subscription) * PAYMENTS_PER_YEAR.get(cycle, 12)


def parse_date(value):
    """ISO date with a plausible year, otherwise None."""
    try:
        parsed = date.fromisoformat(str(value or ''))
    except ValueError:
        return None
    return parsed if 2000 <= parsed.year <= 2100 else None


def payment_state(service, today=None):
    """'overdue', 'soon' or '' for a service that is still in use."""
    if (service.get('status') or 'active') not in ('active', 'trial'):
        return ''
    due = parse_date((service.get('subscription') or {}).get('next_payment_date'))
    if not due:
        return ''
    today = today or date.today()
    if due < today:
        return 'overdue'
    return 'soon' if due <= today + timedelta(days=PAYMENT_SOON_DAYS) else ''


def feature_list(service):
    raw = service.get('features') or []
    return [_text(item) for item in (raw.split(',') if isinstance(raw, str) else raw) if _text(item)]


def known_types(schema, services):
    """Built-in types followed by the user's own ones, without case duplicates."""
    result = {}
    for value in list(schema.get('service_types') or []) + sorted(
            (_text(s.get('service_type')) for s in services), key=str.casefold):
        if value:
            result.setdefault(value.casefold(), value)
    return list(result.values())


def known_features(services):
    """Every feature in use, one spelling per feature, alphabetically."""
    result = {}
    for service in services:
        for item in feature_list(service):
            result.setdefault(item.casefold(), item)
    return sorted(result.values(), key=str.casefold)


def canonical(value, known):
    """Reuse the existing spelling when only letter case or spacing differs."""
    value = _text(value)
    return next((item for item in known if item.casefold() == value.casefold()), value)


def normalize_features(raw, known=()):
    result = {}
    for item in str(raw or '').split(','):
        item = canonical(item, known)
        if item:
            result.setdefault(item.casefold(), item)
    return list(result.values())
