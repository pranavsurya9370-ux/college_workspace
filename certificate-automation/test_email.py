import os
import sys
from pathlib import Path

from email_service import send_certificate


def main():
    test_email = os.getenv("TEST_EMAIL_ADDRESS") or (sys.argv[1] if len(sys.argv) > 1 else "")
    student_name = os.getenv("TEST_STUDENT_NAME") or (sys.argv[2] if len(sys.argv) > 2 else "Test Student")
    pdf_file = os.getenv("TEST_PDF_PATH") or (sys.argv[3] if len(sys.argv) > 3 else "")

    if not test_email or not pdf_file:
        print(
            "Usage: python test_email.py <recipient_email> [student_name] <pdf_path>\n"
            "Or set TEST_EMAIL_ADDRESS, TEST_STUDENT_NAME, and TEST_PDF_PATH in .env."
        )
        sys.exit(1)

    if not Path(pdf_file).is_file():
        print(f"PDF file not found: {pdf_file}")
        sys.exit(1)

    send_certificate(
        receiver_email=test_email,
        student_name=student_name,
        pdf_path=pdf_file,
    )
    print("Test email completed.")


if __name__ == "__main__":
    main()
