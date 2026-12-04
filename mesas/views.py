from django.shortcuts import render


def home(request):
    """Página inicial.

    Provisória: no M2 vira a lista de lojas (ou redireciona para a loja da demo).
    """
    return render(request, 'mesas/home.html')
