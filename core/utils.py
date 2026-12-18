"""Small helpers shared by every app's views."""
from functools import wraps

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import render


def json_error(message, status, **extra):
    return JsonResponse({"error": message, **extra}, status=status)


def form_errors(form, message="Please fix the highlighted fields."):
    """400 response with each field's errors, shown under the fields by the page."""
    errors = {
        ("non_field" if field == "__all__" else field): [str(e) for e in errs]
        for field, errs in form.errors.items()
    }
    return json_error(message, 400, errors=errors)


def success(request, message, redirect_to, status=200, **extra):
    """Action done: the message is shown as a toast on the next page, which the browser opens."""
    messages.success(request, message)
    return JsonResponse({"message": message, "redirect": redirect_to, **extra}, status=status)


def get_tab(request, allowed, default):
    tab = request.GET.get("tab", default)
    return tab if tab in allowed else default


def api_login_required(view):
    """For JSON API views: 401 if signed out, and 403 / 404 errors returned as JSON."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return json_error("Please sign in to continue.", 401)
        try:
            return view(request, *args, **kwargs)
        except PermissionDenied as exc:
            return json_error(str(exc) or "You don't have permission to do that.", 403)
        except Http404:
            return json_error("We couldn't find that.", 404)

    return wrapper


def forbidden(request, reason="You don't have permission to open this page."):
    """The 'Access denied' page."""
    return render(request, "core/403.html", {"reason": reason}, status=403)


def csrf_failure(request, reason=""):
    """settings.CSRF_FAILURE_VIEW: pages call the API with AJAX, so answer with JSON."""
    return json_error("Your session expired. Please refresh the page and try again.", 403)


def api_not_found(request, *args, **kwargs):
    return json_error("API endpoint not found.", 404)
