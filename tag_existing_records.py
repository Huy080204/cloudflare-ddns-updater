"""
One-off migration helper: bulk-set the DDNS_TAG comment on existing A records
so update_dns.py's tag-based discovery picks them up. Run once, then delete.

Usage:
    python tag_existing_records.py --list          # list ALL A records in every zone (no changes)
    python tag_existing_records.py --tag test,fe    # tag only the given subdomains
    python tag_existing_records.py --tag-all        # tag EVERY A record in every zone (dangerous, see warning)
"""
import os
import sys
import requests
from dotenv import load_dotenv

load_dotenv()

API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN")
DDNS_TAG = os.getenv("DDNS_TAG", "ddns-auto")

HEADERS = {
    'Authorization': f'Bearer {API_TOKEN}',
    'Content-Type': 'application/json',
}


def get_all_zones():
    zones = []
    page = 1
    per_page = 50
    while True:
        response = requests.get(
            f'https://api.cloudflare.com/client/v4/zones?page={page}&per_page={per_page}',
            headers=HEADERS
        )
        result = response.json()
        if not result['success']:
            raise Exception(f"Failed to fetch zones: {result}")
        zones.extend(result['result'])
        if page * per_page >= result['result_info']['total_count']:
            break
        page += 1
    return zones


def get_all_a_records(zone_id):
    """Return every A record in the zone (paginated, no name filter)."""
    records = []
    page = 1
    per_page = 100
    while True:
        response = requests.get(
            f'https://api.cloudflare.com/client/v4/zones/{zone_id}/dns_records'
            f'?type=A&page={page}&per_page={per_page}',
            headers=HEADERS
        )
        result = response.json()
        if not result['success']:
            raise Exception(f"Failed to fetch DNS records: {result}")
        records.extend(result['result'])
        if page * per_page >= result['result_info']['total_count']:
            break
        page += 1
    return records


def set_comment(zone_id, record_id, comment):
    url = f'https://api.cloudflare.com/client/v4/zones/{zone_id}/dns_records/{record_id}'
    return requests.patch(url, headers=HEADERS, json={"comment": comment})


def list_all_records():
    zones = get_all_zones()
    for zone in zones:
        records = get_all_a_records(zone['id'])
        print(f"\n=== {zone['name']} ({len(records)} A records) ===")
        for r in records:
            tag_mark = "✅ tagged" if r.get('comment') == DDNS_TAG else "—"
            print(f"  {r['name']:<40} → {r['content']:<15} [{tag_mark}]")


def tag_records(subdomains=None):
    """subdomains=None means tag every A record in every zone."""
    zones = get_all_zones()
    tagged, skipped = 0, 0

    for zone in zones:
        zone_id = zone['id']
        records = get_all_a_records(zone_id)

        if subdomains is not None:
            wanted_names = {
                zone['name'] if sub == '@' else f"{sub}.{zone['name']}"
                for sub in subdomains
            }
            records = [r for r in records if r['name'] in wanted_names]

        for record in records:
            if record.get('comment') == DDNS_TAG:
                print(f"✔ {record['name']} already tagged")
                skipped += 1
                continue

            response = set_comment(zone_id, record['id'], DDNS_TAG)
            if response.ok:
                print(f"🏷  Tagged {record['name']}")
                tagged += 1
            else:
                print(f"❌ Failed to tag {record['name']}: {response.text}")

    print(f"\nDone. Tagged: {tagged}, already tagged: {skipped}")


def main():
    args = sys.argv[1:]

    if not args or args[0] == '--list':
        list_all_records()
        return

    if args[0] == '--tag-all':
        print(f"⚠️  This will tag EVERY A record in EVERY zone with '{DDNS_TAG}'.")
        print("    update_dns.py will then overwrite ALL of them to this machine's public IP,")
        print("    including any subdomain that currently points to a different server.")
        confirm = input("Type 'yes' to continue: ")
        if confirm.strip().lower() != 'yes':
            print("Aborted.")
            return
        tag_records(subdomains=None)
        return

    if args[0] == '--tag' and len(args) > 1:
        subdomains = [s.strip() for s in args[1].split(',') if s.strip()]
        tag_records(subdomains=subdomains)
        return

    print(__doc__)


if __name__ == "__main__":
    main()
