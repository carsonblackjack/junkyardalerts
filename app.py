import sys

from dotenv import load_dotenv

from error_reports import start_error_reports

load_dotenv()
start_error_reports()

from scrape_job import run_scrape

if __name__ == "__main__":
    run_scrape(send_summary="--summary" in sys.argv)
