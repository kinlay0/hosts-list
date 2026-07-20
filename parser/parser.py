import os
import sys
import time
import itertools
import threading
import dns.resolver
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests

url = ["https://raw.githubusercontent.com/kinlay0/IPSets-For-Bypass-in-Russia/refs/heads/main/%D0%A0%D0%B0%D0%B7%D0%B1%D0%BB%D0%BE%D0%BA%D0%B8%D1%80%D0%BE%D0%B2%D0%BA%D0%B0%20%D0%BC%D0%BD%D0%BE%D0%B6%D0%B5%D1%81%D1%82%D0%B2%D0%B0%20%D1%81%D0%B5%D1%80%D0%B2%D0%B8%D1%81%D0%BE%D0%B2(%D0%BF%D1%80%D0%B8%D0%BC%D0%B5%D1%80%20-%20ChatGPT)/hosts"]

url_block = ["https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/pro-onlydomains.txt"]

domains_exclude = [
    "yougame.biz",
]

_env_value = os.environ.get("CHECK_DNS")
if _env_value is not None:
    CHECK_DNS = _env_value.lower() == "true"
else:
    answer = input("проверять резолв доменов в block.txt? это может занять больше часа (y/n): ").strip().lower()
    CHECK_DNS = answer in ("y", "yes", "д", "да")

dns_servers = [
    "8.8.8.8",       # google
    "1.1.1.1",       # cloudflare
]

# dns.resolver стучится по порядку. сначала на первый сервер в списке, второй это просто
# запасной на случай сбоя. Если оставить один и тот же порядок для всех запросов, вся нагрузка
# пойдет в один айпи и упрется в его лимит запросов в секунду (у google это 100/сек с одного айпи),
# из-за чего живые домены начнут ошибочно считаться мертвыми.
resolver_a = dns.resolver.Resolver()
resolver_a.nameservers = dns_servers
resolver_a.timeout = 1.5
resolver_a.lifetime = 1.5

resolver_b = dns.resolver.Resolver()
resolver_b.nameservers = list(reversed(dns_servers))
resolver_b.timeout = 1.5
resolver_b.lifetime = 1.5

_resolver_toggle = itertools.cycle([True, False])

def classify(domain):
    #   'alive'   - домен резолвится
    #   'dead'    - такого домена нет
    #   'unknown' - сервер не ответил вовремя, будет смысл перепроверить еще раз
    r = resolver_a if next(_resolver_toggle) else resolver_b
    try:
        r.resolve(domain, 'A')
        return 'alive'
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return 'dead'
    except Exception:
        return 'unknown'

                            # ретраи
def resolves_retry(domain, retries=4):
    for attempt in range(retries):
        status = classify(domain)
        if status == 'alive':
            return True
        if status == 'dead':
            return False
        if attempt < retries - 1:
            time.sleep(0.3 * (attempt + 1))
    return False

def download(link):
    try:
        r = requests.get(link, timeout=5)
        if r.status_code == 200:
            return r.text.splitlines()
        print("сервер ответил не 200, код:", r.status_code)
    except:
        print("не получилось скачать:", link)
    return []

print("скачиваю файл...")
lines = []
for u in url:
    lines = download(u)
    if lines:
        break
print("скачал, строк:", len(lines))

if not lines:
    print("пробую локальный файл hosts.txt")
    try:
        with open('parser/hosts.txt', 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
        print("открыл, строк:", len(lines))
    except FileNotFoundError:
        print("нет файла parser/hosts.txt, дальше делать нечего")
        exit()

block_domains = []
block_seen = set()

proxy_seen = set()
proxy_count = 0
proxy = open('proxy.txt', 'w', encoding='utf-8')

for line in lines:
    line = line.strip()
    if line == '' or line.startswith('#'):
        continue

    parts = line.split(None, 1)  # делим по пробелам на айпи и все остальное (умоляю не трогай больше)
    if len(parts) < 2:
        continue

    ip, domain = parts
    domain = domain.split('#')[0].strip()

    if ip == '0.0.0.0':
        if domain not in block_seen and domain not in domains_exclude:
            block_seen.add(domain)
            block_domains.append(domain)
    else:
        key = ip + ' ' + domain
        if key not in proxy_seen:
            proxy_seen.add(key)
            proxy.write(ip + ' ' + domain + '\n')
            proxy_count += 1

proxy.close()

for b_url in url_block:
    print("скачиваю block-лист:", b_url)
    b_lines = download(b_url)

    added = 0
    for line in b_lines:
        domain = line.strip().split('#')[0].strip()
        if domain and domain not in block_seen and domain not in domains_exclude:
            block_seen.add(domain)
            block_domains.append(domain)
            added += 1
    print("добавил доменов:", added)

def _format_time(seconds):
    seconds = int(max(seconds, 0))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}ч {m:02d}м {s:02d}с"
    if m:
        return f"{m}м {s:02d}с"
    return f"{s}с"

def start_spinner(label, total, progress):
    stop_event = threading.Event()
    spinner_chars = itertools.cycle(['|', '/', '—', '\\'])
    start_time = time.time()

    def spin():
        while not stop_event.is_set():
            checked = progress[0]
            elapsed = time.time() - start_time
            if checked > 0:
                rate = checked / elapsed
                remaining = (total - checked) / rate if rate > 0 else 0
                eta = _format_time(remaining)
            else:
                eta = "считаю..."
            line = f"\r{next(spinner_chars)} {label}: {checked}/{total} - прошло {_format_time(elapsed)}, осталось примерно {eta}    "
            sys.stdout.write(line)
            sys.stdout.flush()
            time.sleep(0.15)
        sys.stdout.write("\r" + " " * 100 + "\r")
        sys.stdout.flush()

    t = threading.Thread(target=spin, daemon=True)
    t.start()
    return stop_event, t

def stop_spinner(stop_event, t):
    stop_event.set()
    t.join()

def run_checks(label, domains, worker, max_workers, error_result):
    progress = [0]
    spinner_stop, spinner_thread = start_spinner(label, len(domains), progress)

    results = []
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {ex.submit(worker, d): d for d in domains}
        for f in as_completed(futures):
            domain = futures[f]
            progress[0] += 1
            try:
                result = f.result()
            except Exception:
                result = error_result
            results.append((domain, result))

    stop_spinner(spinner_stop, spinner_thread)
    return results

if CHECK_DNS:
    print("проверяю резолв доменов из block.txt через", ', '.join(dns_servers), "- это займет время...")

    def run_pass(label_prefix, domains):
        phase1_results = run_checks(f"{label_prefix} фаза 1", domains, classify, max_workers=150, error_result='unknown')

        alive = set()
        unknown_domains = []

        for domain, status in phase1_results:
            if status == 'alive':
                alive.add(domain)
            elif status != 'dead':
                unknown_domains.append(domain)

        print(f"{label_prefix} фаза 1 завершена, alive: {len(alive)}, dead: {len(domains) - len(alive) - len(unknown_domains)}, unknown: {len(unknown_domains)}")

        # перепроверяет только те, где сервер не ответил вовремя
        if unknown_domains:
            phase2_results = run_checks(f"{label_prefix} фаза 2", unknown_domains, resolves_retry, max_workers=100, error_result=False)
            for domain, ok in phase2_results:
                if ok:
                    alive.add(domain)
            print(f"{label_prefix} фаза 2 завершена")

        return alive

    # прогон 1
    alive_pass1 = run_pass("прогон 1,", block_domains)
    failed_pass1 = [d for d in block_domains if d not in alive_pass1]
    print(f"прогон 1 завершён: живых {len(alive_pass1)}, провалили {len(failed_pass1)}")

    # прогон 2: проверяем только те, что провалили прогон 1
    # домен удаляется только если провалил оба прогона
    print(f"\nпрогон 2: перепроверяю {len(failed_pass1)} доменов, которые провалили прогон 1...")
    alive_pass2 = run_pass("прогон 2,", failed_pass1)

    dead_both = [d for d in failed_pass1 if d not in alive_pass2]
    alive_final = alive_pass1 | alive_pass2

    print(f"\nпрогон 2 завершён: из {len(failed_pass1)} проверенных ожило {len(alive_pass2)}, подтверждено мёртвых: {len(dead_both)}")

    block_domains = [d for d in block_domains if d in alive_final]

    with open('removed.txt', 'w', encoding='utf-8') as f:
        f.write(f"# удалено доменов: {len(dead_both)}\n")
        for domain in dead_both:
            f.write(domain + '\n')

    print(f"проверка резолва завершена, удалено неразрешающихся доменов: {len(dead_both)}")
else:
    print("проверка резолва пропущена")

with open('block.txt', 'w', encoding='utf-8') as f:
    for domain in block_domains:
        f.write(domain + '\n')

print("готово! proxy.txt -", proxy_count, "строк, block.txt -", len(block_domains), "строк")