
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render


GLOSSARY = [
    ("Stock", "A share represents partial ownership in a company."),
    ("ETF", "An exchange-traded fund holds a collection of investments and trades on an exchange."),
    ("Liquidity", "How easily an asset can be bought or sold without materially affecting its price."),
    ("Order block", "A price area traders watch as a possible source of buying or selling interest."),
    ("Fair value gap", "A three-candle price imbalance some technical traders use in chart analysis."),
    ("Market structure", "The sequence of highs and lows used to describe a market's direction."),
]


def signup(request):
    form = UserCreationForm(request.POST or None)

    if form.is_valid():
        login(request, form.save())
        return redirect("home")

    return render(request, "signup.html", {"form": form})


@login_required
def adminpanel(request):
    if not request.user.is_staff:
        raise PermissionDenied

    return render(request, "adminpanel.html")


def practice(request):
    return render(request, "practice.html", {"glossary": GLOSSARY})
