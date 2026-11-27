"""Store a platform's Canvas API Developer Key (the secret is read from stdin, never echoed or logged).

    python manage.py set_api_key 2 10000000000020        # then paste the secret and press Enter
"""

import getpass
import sys

from django.core.management.base import BaseCommand, CommandError

from tool.models import Platform


class Command(BaseCommand):
    help = "Store the Canvas API Developer Key (client ID + secret) for a platform."

    def add_arguments(self, parser):
        parser.add_argument("platform_id", type=int)
        parser.add_argument("client_id")

    def handle(self, platform_id, client_id, **options):
        platform = Platform.objects.filter(pk=platform_id).first()
        if not platform:
            ids = ", ".join(f"{p.pk} ({p.name})" for p in Platform.objects.all())
            raise CommandError(f"No platform {platform_id}. Platforms: {ids or 'none'}")
        secret = (getpass.getpass("API key secret: ") if sys.stdin.isatty() else sys.stdin.readline()).strip()
        if not secret:
            raise CommandError("No secret given.")
        platform.api_client_id = client_id.strip()
        platform.api_client_secret = secret
        platform.save(update_fields=["api_client_id", "api_client_secret_encrypted"])
        state = "ready" if platform.api_ready else "saved, but canvas_url is empty (launch once from Canvas first)"
        self.stdout.write(f"API key for '{platform}': {state}.")
