from django.apps import apps
from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.timezone import now
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST

from functools import cache

import json
import logging
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .conf import settings
from .models import TelegramWebhook
from .utils import artshow_settings

logger = logging.getLogger(__name__)


@cache
def api_url():
    return f'https://api.telegram.org/bot{settings.ARTSHOW_TELEGRAM_BOT_TOKEN}'


@cache
def session():
    s = requests.Session()
    retries = Retry(
        total=3,
        backoff_factor=0.5,
        status_forcelist=[500, 502, 503, 504],
        allowed_methods=frozenset(['GET', 'POST']),
    )
    adapter = HTTPAdapter(max_retries=retries)
    s.mount('https://', adapter)
    return s


@permission_required('artshow.is_artshow_staff')
@require_http_methods(["GET", "POST"])
def set_webhook(request):
    if request.method == 'GET':
        response = session().get(f'{api_url()}/getWebhookInfo', timeout=10)
        try:
            webhook_info = response.json()
        except requests.exceptions.JSONDecodeError:
            webhook_info = "Invalid response JSON."
        return render(request, 'artshow/workflows_telegram_webhook.html',
                      {'webhook_info': webhook_info})
    elif request.method == 'POST':
        response = session().get(f'{api_url()}/setWebhook', params={
            'url': f'{settings.SITE_ROOT_URL}{reverse('telegram-webhook')}',
            'secret_token': settings.ARTSHOW_TELEGRAM_WEBHOOK_SECRET
        }, timeout=10)
        if response.status_code == 200:
            messages.success(request, 'Webhook configured successfully')
        else:
            messages.error(request, f'Failed to configure webhook: {response.text}')
        return redirect('telegram-configure-webhook')


@permission_required('artshow.is_artshow_staff')
@require_POST
def delete_webhook(request):
    response = session().get(f'{api_url()}/deleteWebhook', timeout=10)
    if response.status_code == 200:
        messages.success(request, 'Webhook deleted successfully')
    else:
        messages.error(request, f'Failed to delete webhook: {response.text}')
    return redirect('telegram-configure-webhook')


def send_message(chat_id, text):
    response = session().post(f'{api_url()}/sendMessage', data={
        'chat_id': chat_id,
        'parse_mode': 'HTML',
        'text': text
    }, timeout=10)
    if response.status_code != 200:
        raise Exception(f'Failed to send Telegram message ({response.status_code}): {response.text}')


def make_send_message_payload(chat_id, text):
    return {
        'method': 'sendMessage',
        'chat_id': chat_id,
        'parse_mode': 'HTML',
        'text': text,
    }


def process_start_command(message, args):
    chat_id = message['chat']['id']
    bid_url = f'{settings.SITE_ROOT_URL}{reverse("artshow-bid")}'

    if len(args) != 1 or not args[0]:
        return make_send_message_payload(
            chat_id,
            f'To enable notifications, please use the Telegram link in the <a href="{bid_url}">bidder portal</a>.'
        )

    code = args[0]
    username = message.get('from', {}).get('username') or ''
    Person = apps.get_model(settings.ARTSHOW_PERSON_CLASS)

    with transaction.atomic():
        person = Person.objects.select_for_update().filter(
            telegram_confirmation_code=code
        ).first()
        if person is not None:
            person.telegram_chat_id = chat_id
            person.telegram_username = username
            person.telegram_confirmation_code = ''
            person.save(update_fields=[
                'telegram_chat_id',
                'telegram_username',
                'telegram_confirmation_code',
            ])

    if person is None:
        return make_send_message_payload(
            chat_id,
            f'This verification link is invalid or has already been used. Please check your notification settings in the <a href="{bid_url}">bidder portal</a>.'
        )

    return make_send_message_payload(
        chat_id,
        render_to_string('artshow/telegram_welcome_message.txt', {
            'artshow_settings': artshow_settings,
        })
    )


def process_message(message):
    chat = message.get('chat', {})
    if chat.get('type') != 'private':
        return None

    text = message.get('text')
    if not text:
        return None

    parts = text.split()
    if parts and parts[0] == '/start':
        return process_start_command(message, parts[1:])

    chat_id = chat['id']
    return make_send_message_payload(
        chat_id,
        f'Messages to this bot are not monitored. Please e-mail <a href="mailto:{settings.ARTSHOW_ADMIN_EMAIL}">{settings.ARTSHOW_ADMIN_EMAIL}</a>.'
    )


def process_update(body):
    if 'message' in body:
        return process_message(body['message'])
    return None


@csrf_exempt
@require_POST
def webhook(request):
    if request.headers.get('X-Telegram-Bot-Api-Secret-Token') != settings.ARTSHOW_TELEGRAM_WEBHOOK_SECRET:
        logger.debug('Received webhook with invalid secret!')
        return HttpResponse(status=403)

    body = request.body.decode('utf-8')
    try:
        body = json.loads(body)
    except json.JSONDecodeError:
        logger.exception('Received webhook with invalid JSON!')
        return HttpResponse(status=400)

    webhook = TelegramWebhook(timestamp=now(), body=body)
    webhook.save()

    try:
        reply = process_update(body)
    except Exception:
        logger.exception('Failed to process webhook!')
        return HttpResponse(status=200)

    if reply is not None:
        return JsonResponse(reply)

    return HttpResponse(status=200)
