import re
from datetime import datetime

def extract_daily_amount_entries(text: str) -> str:
    lines = text.splitlines()
    tagged_entries = []
    i = 0

    date_pattern = re.compile(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{2,4})\b")
    inr_pattern = re.compile(r"INR\s*([0-9,]+\.\d{2})")

    while i < len(lines):
        date_match = date_pattern.search(lines[i])
        if date_match:
            try:
                # Parse and normalize the date
                day, month_str, year = date_match.groups()
                if len(year) == 2:
                    year = "20" + year
                parsed_date = datetime.strptime(f"{day} {month_str} {year}", "%d %b %Y").strftime("%Y-%m-%d")

                # Search for INR in next 5 lines max
                for j in range(i + 1, min(i + 6, len(lines))):
                    inr_match = inr_pattern.search(lines[j])
                    if inr_match:
                        amount = f"INR{inr_match.group(1).replace(',', '')}"
                        tagged_entries.append(f"[DAILY_ENTRY] date={parsed_date} amount={amount}")
                        break
            except Exception:
                pass
        i += 1

    # Inject tagged entries at the end
    if tagged_entries:
        tagged_text = "\n".join(tagged_entries)
        return text.strip() + "\n\n" + tagged_text
    return text
