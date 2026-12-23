from celery import shared_task

from .closure import expire_due


@shared_task(ignore_result=True)
def expire_exams():
    return expire_due()
