"""Own-account facade for shared modules; privileged admin operations stay private."""
from core.context import get_account_context


def _actor():
    actor = get_account_context()
    if actor is None:
        from bot.utils.custom_extensions import _get_current_extension_account_id, _get_current_extension_telegram_id
        from core.context import AccountContext
        from database import requests as db
        user_id, telegram_id = _get_current_extension_account_id(), _get_current_extension_telegram_id()
        user = db.get_user_by_id(user_id) if user_id else (db.get_user_by_telegram_id(telegram_id) if telegram_id else None)
        if user is None:
            raise RuntimeError('a bound account operation is required')
        actor = AccountContext(user['id'], user.get('telegram_id'), 'telegram' if telegram_id else 'system')
    return actor


class SharedCoreFacade:
    def __init__(self, module_id):
        self._module_id = module_id

    def bind_webhook_reference(self, name, reference):
        from .webhooks import bind_reference
        return bind_reference(_actor(), self._module_id, name, reference)

    def get_current_user(self):
        from bot.services.extension_user_snapshot import build_extension_account_snapshot
        return build_extension_account_snapshot(_actor().account_id)

    def list_current_user_key_summaries(self):
        from bot.utils.extension_core import ExtensionCoreAPI
        return ExtensionCoreAPI(self._module_id).list_current_user_key_summaries()

    async def import_subscription(self, subscription_url: str, group_id: int | None = None) -> dict:
        """Link to the bound owner through the same operation as the stock HTTP API."""
        from bot.utils.extension_core import _ensure_new_mutation_allowed, _normalize_positive_int
        from core.results import CoreError
        from core.subscription_import import import_subscription

        _ensure_new_mutation_allowed('import_subscription')
        actor = _actor()
        if not isinstance(subscription_url, str):
            raise TypeError('subscription_url must be a string')
        if group_id is not None:
            group_id = _normalize_positive_int(group_id, 'group_id')
        try:
            result = await import_subscription(actor, subscription_url, group_id)
        except CoreError as error:
            return {'ok': False, 'state': None, 'key_ids': [], 'groups': [],
                    'error': {'code': error.code, 'retryable': error.retryable}}
        return {'ok': True, 'state': result['state'], 'key_ids': result['key_ids'],
                'groups': result['groups'], 'error': None}

    def preview_payment_price(self, *, purpose, tariff_id=None, key_id=None, nominal_amount_minor=None):
        from bot.services.payment_pricing import preview_payment_price
        return preview_payment_price(user_id=_actor().account_id, purpose=purpose, tariff_id=tariff_id,
                                     key_id=key_id, nominal_amount_minor=nominal_amount_minor)

    async def add_balance_bonus(self, *, amount_minor, reason, idempotency_key):
        from bot.utils.extension_core import ExtensionCoreAPI
        return await ExtensionCoreAPI(self._module_id).add_balance_bonus(
            user_id=_actor().account_id, cents=amount_minor, reason=reason, idempotency_key=idempotency_key)

    async def debit_balance(self, *, amount_minor, reason, idempotency_key):
        from bot.utils.extension_core import ExtensionCoreAPI
        return await ExtensionCoreAPI(self._module_id).debit_balance(
            user_id=_actor().account_id, amount_minor=amount_minor, reason=reason, idempotency_key=idempotency_key)

    async def grant_days_to_first_active_key(self, *, days, reason, idempotency_key):
        from bot.utils.extension_core import _ensure_new_mutation_allowed, _normalize_positive_int
        from bot.services.extension_core_ops import apply_extension_core_operation
        _ensure_new_mutation_allowed('grant_days_to_first_active_key')
        return await apply_extension_core_operation(
            extension_id=self._module_id, idempotency_key=idempotency_key,
            operation='grant_days_to_first_active_key', target_user_id=_actor().account_id,
            amount=_normalize_positive_int(days, 'days'), reason=reason, _atomic_days=True)

    async def create_quote(self, inputs):
        from bot.utils.extension_core import _ensure_new_mutation_allowed
        from core.payment_offers import create_extension_offer
        _ensure_new_mutation_allowed('create_quote')
        return await create_extension_offer(_actor(), inputs)

    async def prepare_order(self, quote_id, idempotency_key):
        from bot.utils.extension_core import _ensure_new_mutation_allowed
        from core.payment_offers import create_order
        _ensure_new_mutation_allowed('prepare_order')
        from core.extension_key_terms import require_lifecycle_lock_available
        actor = _actor()
        require_lifecycle_lock_available(actor)
        return await create_order(actor, quote_id, idempotency_key)

    async def start_order(self, order_id):
        from bot.utils.extension_core import _ensure_new_mutation_allowed
        from core.payments import start_order
        _ensure_new_mutation_allowed('start_order')
        from core.extension_key_terms import require_lifecycle_lock_available
        actor = _actor()
        require_lifecycle_lock_available(actor)
        return await start_order(actor, order_id)

    async def attach_server_to_key(self, key_id: int, server_id: int) -> dict:
        """Complete an owned draft without granting or replacing access."""
        from bot.utils.extension_core import _ensure_new_mutation_allowed
        from core.extension_keys import attach_server_to_key
        _ensure_new_mutation_allowed('attach_server_to_key')
        return await attach_server_to_key(_actor(), key_id, server_id)

    async def issue_key(self, *, tariff_id=None, custom_terms=None, server_id=None, reason, idempotency_key):
        from bot.utils.extension_core import _ensure_new_mutation_allowed
        from core.extension_keys import grant_key
        _ensure_new_mutation_allowed('issue_key')
        return await grant_key(_actor(), self._module_id, tariff_id=tariff_id, custom_terms=custom_terms,
                               server_id=server_id, reason=reason, idempotency_key=idempotency_key)

    async def renew_key(self, key_id, *, tariff_id=None, custom_terms=None, reason, idempotency_key):
        from bot.utils.extension_core import _ensure_new_mutation_allowed
        from core.extension_keys import grant_key
        _ensure_new_mutation_allowed('renew_key')
        from core.extension_key_terms import integer
        integer(key_id, 'key_id', minimum=1, maximum=2**63 - 1)
        return await grant_key(_actor(), self._module_id, key_id=key_id, tariff_id=tariff_id,
                               custom_terms=custom_terms, reason=reason, idempotency_key=idempotency_key)

    def get_order_status(self, order_id):
        from core.payments import order_status
        return order_status(_actor(), order_id)

    async def send_current_user_page(self, page_key):
        from bot.utils.extension_core import ExtensionCoreAPI
        return await ExtensionCoreAPI(self._module_id).send_current_user_page(page_key)

    def list_support_threads(self, *, limit=20, offset=0):
        from core.support import list_threads
        return list_threads(_actor(), self._module_id, limit=limit, offset=offset)

    def get_support_history(self, thread_id, *, limit=50, before_message_id=None):
        from core.support import history
        return history(_actor(), self._module_id, thread_id, limit=limit, before_message_id=before_message_id)

    def get_uploaded_file(self, file_id):
        from core.uploads import describe, record
        return describe(record(_actor(), self._module_id, file_id))

    def read_uploaded_file(self, file_id):
        from core.uploads import read
        return read(_actor(), self._module_id, file_id)

    def save_uploaded_file(self, file_id, path):
        from core.uploads import save
        return save(_actor(), self._module_id, file_id, path)

    async def create_support_thread(self, *, text='', file_id=None, idempotency_key):
        from bot.utils.extension_core import _ensure_new_mutation_allowed
        from core.support import write_message
        _ensure_new_mutation_allowed('create_support_thread')
        return await write_message(_actor(), self._module_id, text, idempotency_key, file_id=file_id)

    async def reply_support_thread(self, thread_id, *, text='', file_id=None, idempotency_key):
        from bot.utils.extension_core import _ensure_new_mutation_allowed
        from core.support import write_message
        _ensure_new_mutation_allowed('reply_support_thread')
        return await write_message(_actor(), self._module_id, text, idempotency_key, thread_id=thread_id, file_id=file_id)
