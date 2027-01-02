import json
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from peeps.models import Person

from .. import telegram
from ..models import TelegramWebhook


@override_settings(
    ARTSHOW_TELEGRAM_WEBHOOK_SECRET='test-secret',
    ARTSHOW_TELEGRAM_BOT_TOKEN='123:test-token',
    SITE_ROOT_URL='https://artshow.example.com',
    SITE_NAME='Test Art Show',
    ARTSHOW_ADMIN_EMAIL='admin@example.com',
)
class TelegramWebhookTests(TestCase):

    def setUp(self):
        self.webhook_url = reverse('telegram-webhook')
        self.bid_url = f'https://artshow.example.com{reverse("artshow-bid")}'
        self.person = Person.objects.create(
            name='Alice Bidder',
            telegram_confirmation_code='valid_nonce-12345',
        )

    def post_webhook(self, payload, secret='test-secret'):
        headers = {}
        if secret is not None:
            headers['HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN'] = secret
        body = payload if isinstance(payload, str) else json.dumps(payload)
        return self.client.post(
            self.webhook_url,
            data=body,
            content_type='application/json',
            **headers,
        )

    def test_webhook_rejects_invalid_secret(self):
        response = self.post_webhook({'message': {}}, secret='wrong-secret')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(TelegramWebhook.objects.count(), 0)

    def test_webhook_rejects_invalid_json(self):
        with self.assertLogs('artshow.telegram', level='ERROR'):
            response = self.post_webhook('not valid json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(TelegramWebhook.objects.count(), 0)

    def test_start_with_valid_nonce(self):
        response = self.post_webhook({
            'update_id': 1,
            'message': {
                'chat': {'id': 987654321, 'type': 'private'},
                'from': {'id': 987654321, 'username': 'alice_tg'},
                'text': '/start valid_nonce-12345',
            },
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(TelegramWebhook.objects.count(), 1)
        self.person.refresh_from_db()
        self.assertEqual(self.person.telegram_chat_id, 987654321)
        self.assertEqual(self.person.telegram_username, 'alice_tg')
        self.assertEqual(self.person.telegram_confirmation_code, '')

        reply = response.json()
        self.assertEqual(reply['method'], 'sendMessage')
        self.assertEqual(reply['chat_id'], 987654321)
        self.assertEqual(reply['parse_mode'], 'HTML')
        self.assertIn('Thank you for signing up for notifications from the Test Art Show.', reply['text'])

    def test_start_with_valid_nonce_without_username(self):
        response = self.post_webhook({
            'update_id': 2,
            'message': {
                'chat': {'id': 123456789, 'type': 'private'},
                'from': {'id': 123456789, 'first_name': 'Alice'},
                'text': '/start valid_nonce-12345',
            },
        })

        self.assertEqual(response.status_code, 200)
        self.person.refresh_from_db()
        self.assertEqual(self.person.telegram_chat_id, 123456789)
        self.assertEqual(self.person.telegram_username, '')
        self.assertEqual(self.person.telegram_confirmation_code, '')

        reply = response.json()
        self.assertEqual(reply['method'], 'sendMessage')
        self.assertEqual(reply['chat_id'], 123456789)
        self.assertIn('Thank you for signing up for notifications from the Test Art Show.', reply['text'])

    def test_start_nonce_cannot_be_replayed(self):
        self.post_webhook({
            'update_id': 3,
            'message': {
                'chat': {'id': 111, 'type': 'private'},
                'from': {'id': 111, 'username': 'alice_tg'},
                'text': '/start valid_nonce-12345',
            },
        })

        response = self.post_webhook({
            'update_id': 4,
            'message': {
                'chat': {'id': 222, 'type': 'private'},
                'from': {'id': 222, 'username': 'other_user'},
                'text': '/start valid_nonce-12345',
            },
        })

        self.assertEqual(response.status_code, 200)
        self.person.refresh_from_db()
        self.assertEqual(self.person.telegram_chat_id, 111)
        self.assertEqual(self.person.telegram_username, 'alice_tg')

        reply = response.json()
        self.assertEqual(reply['method'], 'sendMessage')
        self.assertEqual(reply['chat_id'], 222)
        self.assertIn('invalid or has already been used', reply['text'])
        self.assertIn(self.bid_url, reply['text'])

    def test_start_with_invalid_nonce(self):
        response = self.post_webhook({
            'update_id': 5,
            'message': {
                'chat': {'id': 555, 'type': 'private'},
                'from': {'id': 555, 'username': 'stranger'},
                'text': '/start wrong_nonce',
            },
        })

        self.assertEqual(response.status_code, 200)
        self.person.refresh_from_db()
        self.assertIsNone(self.person.telegram_chat_id)
        self.assertEqual(self.person.telegram_confirmation_code, 'valid_nonce-12345')

        reply = response.json()
        self.assertEqual(reply['method'], 'sendMessage')
        self.assertEqual(reply['chat_id'], 555)
        self.assertIn('invalid or has already been used', reply['text'])
        self.assertIn(self.bid_url, reply['text'])

    def test_start_without_parameter(self):
        response = self.post_webhook({
            'update_id': 6,
            'message': {
                'chat': {'id': 555, 'type': 'private'},
                'from': {'id': 555, 'username': 'alice_tg'},
                'text': '/start',
            },
        })

        self.assertEqual(response.status_code, 200)
        self.person.refresh_from_db()
        self.assertIsNone(self.person.telegram_chat_id)
        self.assertEqual(self.person.telegram_confirmation_code, 'valid_nonce-12345')

        reply = response.json()
        self.assertEqual(reply['method'], 'sendMessage')
        self.assertEqual(reply['chat_id'], 555)
        self.assertIn(self.bid_url, reply['text'])

    def test_start_in_group_chat_ignored(self):
        response = self.post_webhook({
            'update_id': 7,
            'message': {
                'chat': {'id': -100123456, 'type': 'group'},
                'from': {'id': 111, 'username': 'alice_tg'},
                'text': '/start valid_nonce-12345',
            },
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b'')
        self.person.refresh_from_db()
        self.assertIsNone(self.person.telegram_chat_id)
        self.assertEqual(self.person.telegram_confirmation_code, 'valid_nonce-12345')

    def test_regular_text_message(self):
        response = self.post_webhook({
            'update_id': 8,
            'message': {
                'chat': {'id': 555, 'type': 'private'},
                'from': {'id': 555, 'username': 'alice_tg'},
                'text': 'Hello bot!',
            },
        })

        self.assertEqual(response.status_code, 200)
        reply = response.json()
        self.assertEqual(reply['method'], 'sendMessage')
        self.assertEqual(reply['chat_id'], 555)
        self.assertIn('Messages to this bot are not monitored.', reply['text'])
        self.assertIn('admin@example.com', reply['text'])

    def test_session_configures_retries_for_post(self):
        adapter = telegram.session().get_adapter('https://api.telegram.org')
        self.assertEqual(adapter.max_retries.total, 3)
        self.assertIn('POST', adapter.max_retries.allowed_methods)
        self.assertIn('GET', adapter.max_retries.allowed_methods)

    @mock.patch('artshow.telegram.session')
    def test_send_message(self, mock_session):
        telegram.api_url.cache_clear()
        mock_session.return_value.post.return_value = mock.Mock(status_code=200)

        telegram.send_message(12345, 'Hello!')

        mock_session.return_value.post.assert_called_once_with(
            'https://api.telegram.org/bot123:test-token/sendMessage',
            data={
                'chat_id': 12345,
                'parse_mode': 'HTML',
                'text': 'Hello!',
            },
            timeout=10,
        )
