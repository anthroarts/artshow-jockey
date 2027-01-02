from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.http import HttpResponseRedirect
from django.shortcuts import render, redirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.http import require_POST
from django import forms

from .models import Bid, Bidder
from .utils import artshow_settings

from random import randint
import secrets

LOGIN_URL = '/bid/login/'


class RegisterForm(forms.Form):
    name = forms.CharField(
        label="Legal name", label_suffix="",
        max_length=100,
        widget=forms.TextInput(attrs={'class': 'form-control'}))
    email = forms.CharField(
        label="E-mail address", label_suffix="", max_length=100, required=True,
        widget=forms.TextInput(attrs={'class': 'form-control'}))
    phone = forms.CharField(
        label="Phone number", label_suffix="", max_length=40, required=True,
        widget=forms.TextInput(attrs={'class': 'form-control'}))
    address1 = forms.CharField(
        label="Address", label_suffix="", max_length=100, required=True,
        widget=forms.TextInput(attrs={'class': 'form-control'}))
    address2 = forms.CharField(
        label="Address 2", label_suffix="", max_length=100, required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}))
    city = forms.CharField(
        label_suffix="", max_length=100, required=True,
        widget=forms.TextInput(attrs={'class': 'form-control'}))
    state = forms.CharField(
        label_suffix="", max_length=40, required=True,
        widget=forms.TextInput(attrs={'class': 'form-control'}))
    postcode = forms.CharField(
        label="ZIP code", label_suffix="", max_length=20, required=True,
        widget=forms.TextInput(attrs={'class': 'form-control'}))
    country = forms.CharField(
        label_suffix="", max_length=40, required=False, empty_value='USA',
        widget=forms.TextInput(attrs={'class': 'form-control'}))
    at_con_contact = forms.CharField(
        label="At-con contact (optional)", label_suffix="", max_length=100,
        required=False, widget=forms.TextInput(attrs={'class': 'form-control'}))


class ConfirmationForm(forms.Form):
    code = forms.CharField(
        max_length=40, required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Code',
        }))


@login_required(login_url=LOGIN_URL)
def index(request):
    try:
        bidder = Bidder.objects.get(person__user=request.user)
    except Bidder.DoesNotExist:
        return redirect('artshow-bid-register')

    pieces_won, pieces_not_won, pieces_in_voice_auction = bidder.get_results()
    show_has_bids = Bid.objects.filter(invalid=False).exists()

    email_confirmation_form = None
    if bidder.person.email_confirmation_code:
        email_confirmation_form = ConfirmationForm()

    telegram_link = None
    if (artshow_settings.ARTSHOW_TELEGRAM_BOT_USERNAME
            and bidder.person.telegram_chat_id is None):
        if not bidder.person.telegram_confirmation_code:
            bidder.person.telegram_confirmation_code = secrets.token_urlsafe(24)
            bidder.person.save(update_fields=['telegram_confirmation_code'])
        telegram_link = (
            f'https://t.me/{artshow_settings.ARTSHOW_TELEGRAM_BOT_USERNAME}'
            f'?start={bidder.person.telegram_confirmation_code}'
        )

    return render(request, "artshow/bid_index.html", {
        'bidder': bidder,
        'show_has_bids': show_has_bids,
        'pieces_won': pieces_won,
        'pieces_not_won': pieces_not_won,
        'pieces_in_voice_auction': pieces_in_voice_auction,
        'email_confirmation_form': email_confirmation_form,
        'telegram_link': telegram_link,
    })


def login(request):
    if request.user.is_authenticated:
        return HttpResponseRedirect(request.GET.get('next', reverse('artshow-bid')))

    return render(request, "artshow/bid_login.html")


@login_required(login_url=LOGIN_URL)
def register(request):
    if Bidder.objects.filter(person__user=request.user).exists():
        return redirect('artshow-bid')

    person = request.user.person
    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            person.name = form.cleaned_data['name']
            person.address1 = form.cleaned_data['address1']
            person.address2 = form.cleaned_data['address2']
            person.city = form.cleaned_data['city']
            person.state = form.cleaned_data['state']
            person.postcode = form.cleaned_data['postcode']
            person.country = form.cleaned_data['country']
            person.phone = form.cleaned_data['phone']
            person.email = form.cleaned_data['email']
            person.save()

            bidder = Bidder.objects.create(
                person=request.user.person,
                at_con_contact=form.cleaned_data['at_con_contact']
            )
            bidder.save()

            return redirect('artshow-bid')
    else:
        form = RegisterForm({
            'name': person.name,
            'email': person.email,
            'phone': person.phone,
            'address1': person.address1,
            'address2': person.address2,
            'city': person.city,
            'state': person.state,
            'postcode': person.postcode,
            'country': person.country,
        })

    return render(request, "artshow/bid_register.html", {'form': form})


@login_required(login_url=LOGIN_URL)
@require_POST
def send_email_code(request):
    person = request.user.person
    if person.email_confirmed:
        return redirect('artshow-bid')

    person.email_confirmation_code = str(randint(0, 999999)).zfill(6)
    person.save()

    text_content = render_to_string('artshow/bid_email_confirmation.txt', {
        'artshow_settings': artshow_settings,
        'code': person.email_confirmation_code,
    })
    send_mail(
        subject=f'Your confirmation code is {person.email_confirmation_code}',
        message=text_content,
        from_email=artshow_settings.ARTSHOW_EMAIL_SENDER,
        recipient_list=[person.email],
    )

    return redirect('artshow-bid')


@login_required(login_url=LOGIN_URL)
@require_POST
def confirm_email(request):
    person = request.user.person
    if person.email_confirmed:
        return redirect('artshow-bid')

    error = 'Invalid form data.'
    form = ConfirmationForm(request.POST)
    if form.is_valid():
        error = 'Invalid confirmation code.'
        if form.cleaned_data['code'] == person.email_confirmation_code:
            person.email_confirmed = True
            person.email_confirmation_code = ''
            person.save()

            return redirect('artshow-bid')

    form = ConfirmationForm()
    return render(request, "artshow/bid_confirm_email.html", {
        'error': error,
        'form': form
    })
