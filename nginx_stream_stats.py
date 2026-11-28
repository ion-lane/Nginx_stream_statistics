
#!/usr/bin/env python3

import os
import re
import shlex
import json
import html
import argparse
from datetime import datetime, date, timedelta

LOG_FILE = "/var/log/nginx/stream_access.log"
STATS_DIR = "/var/www/html/stats/nginx-stream-stats"
OUTPUT_FILE = "/var/www/html/stats/index.html"


def parse_log_line(line):
    """Разбор строки nginx stream access log."""
    try:
        parts = shlex.split(line)
        data = {}

        for part in parts:
            if "=" in part:
                key, value = part.split("=", 1)
                data[key] = value

        required = (
            "client",
            "backend",
            "bytes_sent",
            "bytes_received"
        )

        if not all(k in data for k in required):
            return None

        data["bytes_sent"] = int(data["bytes_sent"])
        data["bytes_received"] = int(data["bytes_received"])

        if data["bytes_sent"] < 0 or data["bytes_received"] < 0:
            return None

        return data

    except (ValueError, KeyError):
        return None


def format_bytes(size):
    size = float(size)

    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if size < 1024 or unit == "PB":
            return f"{size:,.2f} {unit}"
        size /= 1024


def collect_daily_stats():
    """Сбор статистики из текущего access log."""

    stats = {
        "date": REPORT_DATE.isoformat(),
        "connections": 0,
        "received": 0,
        "sent": 0,
        "backends": {},
        "clients": {}
    }

    skipped = 0

    with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as f:

        for line in f:
            record = parse_log_line(line)

            if record is None:
                skipped += 1
                continue

            client = record["client"]
            backend = record["backend"]

            received = record["bytes_received"]
            sent = record["bytes_sent"]

            # Общая статистика
            stats["connections"] += 1
            stats["received"] += received
            stats["sent"] += sent

            # Статистика backend
            b = stats["backends"].setdefault(backend, {
                "connections": 0,
                "received": 0,
                "sent": 0
            })

            b["connections"] += 1
            b["received"] += received
            b["sent"] += sent

            # Статистика IP -> backend
            c = stats["clients"].setdefault(client, {})

            cb = c.setdefault(backend, {
                "connections": 0,
                "received": 0,
                "sent": 0
            })

            cb["connections"] += 1
            cb["received"] += received
            cb["sent"] += sent

    stats["skipped_lines"] = skipped

    return stats


def save_daily_stats(stats):
    """Сохранение ежедневного JSON."""

    os.makedirs(STATS_DIR, exist_ok=True)

    filename = os.path.join(
        STATS_DIR,
        f"{REPORT_DATE.isoformat()}.json"
    )

    tmp_file = filename + ".tmp"

    with open(tmp_file, "w", encoding="utf-8") as f:
        json.dump(
            stats,
            f,
            ensure_ascii=False,
            indent=2
        )

    os.replace(tmp_file, filename)

    print(f"Daily statistics saved: {filename}")


def load_daily_stats(report_date):
    """Загрузка статистики за конкретный день."""

    filename = os.path.join(
        STATS_DIR,
        f"{report_date.isoformat()}.json"
    )

    if not os.path.isfile(filename):
        return None

    try:
        with open(filename, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def aggregate_stats(days):
    """Объединение статистики за несколько дней."""

    result = {
        "connections": 0,
        "received": 0,
        "sent": 0,
        "backends": {},
        "clients": {},
        "days_found": 0
    }

    for day in days:

        daily = load_daily_stats(day)

        if daily is None:
            continue

        result["days_found"] += 1
        result["connections"] += daily["connections"]
        result["received"] += daily["received"]
        result["sent"] += daily["sent"]

        # Backend
        for backend, values in daily["backends"].items():

            b = result["backends"].setdefault(backend, {
                "connections": 0,
                "received": 0,
                "sent": 0
            })

            b["connections"] += values["connections"]
            b["received"] += values["received"]
            b["sent"] += values["sent"]

        # Clients
        for client, backends in daily["clients"].items():

            c = result["clients"].setdefault(client, {})

            for backend, values in backends.items():

                cb = c.setdefault(backend, {
                    "connections": 0,
                    "received": 0,
                    "sent": 0
                })

                cb["connections"] += values["connections"]
                cb["received"] += values["received"]
                cb["sent"] += values["sent"]

    return result


def build_html():
    """Формирование HTML dashboard."""

    today = REPORT_DATE

    periods = {
        "1": [today],
        "7": [
            today - timedelta(days=i)
            for i in range(7)
        ],
        "365": [
            today - timedelta(days=i)
            for i in range(365)
        ]
    }

    reports = {}

    for period, days in periods.items():
        reports[period] = aggregate_stats(days)

    generated = datetime.now().astimezone().strftime(
        "%Y-%m-%d %H:%M:%S %Z"
    )

    # Передача данных в JavaScript
    json_data = json.dumps(
        reports,
        ensure_ascii=False
    ).replace("</", "<\\/")

    page = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">

<title>Nginx Stream Statistics</title>

<style>

* {
    box-sizing: border-box;
}

body {
    font-family: Arial, sans-serif;
    background: #f4f6f9;
    color: #333;
    margin: 0;
    padding: 25px;
}

.container {
    max-width: 1500px;
    margin: auto;
}

h1, h2 {
    color: #263445;
}

.header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 15px;
    margin-bottom: 25px;
}

.periods {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
}

button {
    border: 0;
    padding: 11px 22px;
    border-radius: 6px;
    background: #dce2e9;
    color: #333;
    cursor: pointer;
    font-size: 14px;
}

button.active {
    background: #1769aa;
    color: white;
}

.cards {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 15px;
    margin-bottom: 30px;
}

.card {
    background: white;
    padding: 22px;
    border-radius: 9px;
    box-shadow: 0 2px 5px #ddd;
}

.card .label {
    color: #777;
    font-size: 13px;
}

.card .value {
    display: block;
    font-size: 23px;
    font-weight: bold;
    margin-top: 10px;
    color: #1769aa;
}

.section {
    margin-bottom: 35px;
}

.table-wrap {
    overflow-x: auto;
    background: white;
    border-radius: 8px;
    box-shadow: 0 2px 5px #ddd;
}

table {
    width: 100%;
    border-collapse: collapse;
    min-width: 700px;
}

th {
    background: #263445;
    color: white;
    text-align: left;
}

th, td {
    padding: 12px 14px;
    border-bottom: 1px solid #e5e5e5;
}

tr:hover {
    background: #f0f5fa;
}

.number {
    text-align: right;
    white-space: nowrap;
}

.ip {
    color: #1769aa;
    font-weight: bold;
}

.backend {
    color: #16834a;
}

.footer {
    color: #888;
    font-size: 12px;
    margin-top: 30px;
}

.empty {
    padding: 25px;
    text-align: center;
    color: #888;
}

@media(max-width: 600px) {
    body {
        padding: 12px;
    }

    .card .value {
        font-size: 19px;
    }
}

</style>
</head>

<body>

<div class="container">

<div class="header">
    <div>
        <h1>Nginx Stream Statistics</h1>
        <div id="period-label"></div>
    </div>

    <div class="periods">
        <button data-period="1" class="active">1 день</button>
        <button data-period="7">7 дней</button>
        <button data-period="365">365 дней</button>
    </div>
</div>

<div class="cards">

    <div class="card">
        <div class="label">Всего соединений</div>
        <span class="value" id="connections">0</span>
    </div>

    <div class="card">
        <div class="label">Входящий трафик</div>
        <span class="value" id="received">0</span>
    </div>

    <div class="card">
        <div class="label">Исходящий трафик</div>
        <span class="value" id="sent">0</span>
    </div>

    <div class="card">
        <div class="label">Общий трафик</div>
        <span class="value" id="total">0</span>
    </div>

</div>

<div class="section">

<h2>Статистика по backend</h2>

<div class="table-wrap">
<table>
<thead>
<tr>
    <th>Backend</th>
    <th class="number">Соединения</th>
    <th class="number">Входящий</th>
    <th class="number">Исходящий</th>
    <th class="number">Всего</th>
</tr>
</thead>
<tbody id="backend-table"></tbody>
</table>
</div>

</div>

<div class="section">

<h2>Статистика по IP и backend</h2>

<div class="table-wrap">
<table>
<thead>
<tr>
    <th>Client IP</th>
    <th>Backend</th>
    <th class="number">Соединения</th>
    <th class="number">Входящий</th>
    <th class="number">Исходящий</th>
    <th class="number">Всего</th>
</tr>
</thead>
<tbody id="client-table"></tbody>
</table>
</div>

</div>

<div class="footer">
    Generated: __GENERATED__
    <br>
    Statistics are stored in daily JSON files.
</div>

</div>

<script>

const REPORTS = __DATA__;

function esc(value) {
    return String(value).replace(/[&<>"']/g, function(c) {
        return {
            '&': '&amp;',
            '<': '&lt;',
            '>': '&gt;',
            '"': '&quot;',
            "'": '&#39;'
        }[c];
    });
}

function bytes(size) {
    size = Number(size);

    const units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];

    for (let i = 0; i < units.length; i++) {
        if (size < 1024 || i === units.length - 1) {
            return size.toLocaleString('en-US', {
                maximumFractionDigits: 2,
                minimumFractionDigits: 2
            }) + ' ' + units[i];
        }

        size /= 1024;
    }
}

function render(period) {

    const stats = REPORTS[period];

    document.getElementById('period-label').textContent =
        period + (period === '1' ? ' день' : ' дней') +
        ' | Дней с данными: ' + stats.days_found;

    document.getElementById('connections').textContent =
        Number(stats.connections).toLocaleString();

    document.getElementById('received').textContent =
        bytes(stats.received);

    document.getElementById('sent').textContent =
        bytes(stats.sent);

    document.getElementById('total').textContent =
        bytes(stats.received + stats.sent);

    // Backend table
    const backendTable = document.getElementById('backend-table');

    const backends = Object.entries(stats.backends).sort(
        (a, b) =>
            (b[1].received + b[1].sent) -
            (a[1].received + a[1].sent)
    );

    backendTable.innerHTML = '';

    for (const [name, value] of backends) {

        backendTable.innerHTML += `
        <tr>
            <td class="backend">${esc(name)}</td>
            <td class="number">${Number(value.connections).toLocaleString()}</td>
            <td class="number">${bytes(value.received)}</td>
            <td class="number">${bytes(value.sent)}</td>
            <td class="number"><b>${bytes(value.received + value.sent)}</b></td>
        </tr>`;
    }

    if (backends.length === 0) {
        backendTable.innerHTML =
            '<tr><td colspan="5" class="empty">Нет данных</td></tr>';
    }

    // Client table
    const clientTable = document.getElementById('client-table');

    const clients = Object.entries(stats.clients).sort(
        (a, b) => a[0].localeCompare(b[0], undefined, {
            numeric: true
        })
    );
    clientTable.innerHTML = '';

    for (const [ip, clientBackends] of clients) {

        const sortedBackends = Object.entries(clientBackends).sort(
            (a, b) =>
                (b[1].received + b[1].sent) -
                (a[1].received + a[1].sent)
        );

        let first = true;

        for (const [backend, value] of sortedBackends) {

            clientTable.innerHTML += `
            <tr>
		<td class="ip">${esc(ip)}</td>
                <td class="backend">${esc(backend)}</td>
                <td class="number">${Number(value.connections).toLocaleString()}</td>
                <td class="number">${bytes(value.received)}</td>
                <td class="number">${bytes(value.sent)}</td>
                <td class="number"><b>${bytes(value.received + value.sent)}</b></td>
            </tr>`;
        }
    }

    if (clients.length === 0) {
        clientTable.innerHTML =
            '<tr><td colspan="6" class="empty">Нет данных</td></tr>';
    }
}

document.querySelectorAll('[data-period]').forEach(button => {

    button.addEventListener('click', () => {

        document.querySelectorAll('[data-period]').forEach(b =>
            b.classList.remove('active')
        );

        button.classList.add('active');

        render(button.dataset.period);
    });

});

render('1');

</script>

</body>
</html>
"""

    page = page.replace("__GENERATED__", html.escape(generated))
    page = page.replace("__DATA__", json_data)

    os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)

    tmp_file = OUTPUT_FILE + ".tmp"

    with open(tmp_file, "w", encoding="utf-8") as f:
        f.write(page)

    os.replace(tmp_file, OUTPUT_FILE)

    print(f"HTML report generated: {OUTPUT_FILE}")


def main():

    global REPORT_DATE

    parser = argparse.ArgumentParser(
        description="Nginx Stream traffic statistics"
    )

    parser.add_argument(
        "--date",
        help="Date assigned to current log, format YYYY-MM-DD"
    )

    args = parser.parse_args()

    if args.date:
        REPORT_DATE = date.fromisoformat(args.date)
    else:
        REPORT_DATE = date.today()

    os.makedirs(STATS_DIR, exist_ok=True)

    print(f"Processing log: {LOG_FILE}")
    print(f"Report date: {REPORT_DATE}")

    stats = collect_daily_stats()

    save_daily_stats(stats)

    build_html()

    print()
    print("Connections:", stats["connections"])
    print("Incoming:", format_bytes(stats["received"]))
    print("Outgoing:", format_bytes(stats["sent"]))
    print("Total:", format_bytes(stats["received"] + stats["sent"]))
    print("Skipped lines:", stats["skipped_lines"])


if __name__ == "__main__":
    main()
