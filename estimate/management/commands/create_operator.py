from getpass import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Tworzy jedno z maksymalnie dwóch kont operatora."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, **options):
        user_model = get_user_model()
        if user_model.objects.count() >= 2:
            raise CommandError("Instancja obsługuje maksymalnie dwa konta operatora.")
        username = options["username"].strip()
        if not username or user_model.objects.filter(username__iexact=username).exists():
            raise CommandError("Nazwa konta jest pusta lub już zajęta.")
        password = getpass("Hasło operatora: ")
        confirmation = getpass("Powtórz hasło: ")
        if not password or password != confirmation:
            raise CommandError("Hasła są puste lub różne.")
        user = user_model(username=username, is_staff=False, is_superuser=False)
        validate_password(password, user)
        user.set_password(password)
        user.save()
        self.stdout.write(self.style.SUCCESS(f"Utworzono konto {username}."))
