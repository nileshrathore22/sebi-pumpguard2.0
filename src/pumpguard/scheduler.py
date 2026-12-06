"""Daily after-market refresh worker."""
from apscheduler.schedulers.blocking import BlockingScheduler

from pumpguard.pipeline import run_pipeline


if __name__ == "__main__":
    scheduler = BlockingScheduler(timezone="Asia/Kolkata")
    scheduler.add_job(run_pipeline, "cron", day_of_week="mon-fri", hour=18, minute=30,
                      id="daily-market-refresh", max_instances=1, coalesce=True)
    scheduler.start()
