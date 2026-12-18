from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.http import JsonResponse
from django.shortcuts import redirect, render, resolve_url
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from core.utils import form_errors


@ensure_csrf_cookie
def login_page(request):
    if request.user.is_authenticated:
        return redirect("expense_list")
    return render(request, "accounts/login.html")


@require_POST
def login_api(request):
    form = AuthenticationForm(request, data=request.POST)
    if not form.is_valid():
        return form_errors(form, "Incorrect username or password.")
    login(request, form.get_user())

    # Go back to the page the user wanted, but only if it is a page on this site
    next_url = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, request.is_secure()):
        next_url = resolve_url("expense_list")
    return JsonResponse({"ok": True, "redirect": next_url})


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("login")
