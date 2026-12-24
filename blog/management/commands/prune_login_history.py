from datetime import timedelta

from axes.models import AccessFailureLog, AccessLog
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = "Hapus riwayat login lebih dari 90 hari tanpa mengubah blokir aktif."

    def handle(self, **options):
        cutoff = timezone.now() - timedelta(days=90)
        for model in (AccessLog, AccessFailureLog):
            count, _ = model.objects.filter(attempt_time__lt=cutoff).delete()
            self.stdout.write(f"{model.__name__}: {count}")
