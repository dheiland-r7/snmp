#!/usr/bin/env python3
############################################
# Multithreaded SNMP data gathering script.#
# Updated V2  Deral Heiland, December 2026 #
############################################
import argparse
import ipaddress
import itertools
import math
from pathlib import Path
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor


def expand_target(target):
    if '/' in target:
        yield from map(str, ipaddress.IPv4Network(target, strict=False))
    elif '-' in target:
        octets = target.split('.')
        if len(octets) != 4:
            raise ValueError(f'Invalid IPv4 range: {target}')
        ranges = []
        for octet in octets:
            parts = octet.split('-')
            if len(parts) not in (1, 2) or not all(p.isascii() and p.isdecimal() for p in parts):
                raise ValueError(f'Invalid IPv4 range: {target}')
            lo, hi = int(parts[0]), int(parts[-1])
            if not 0 <= lo <= hi <= 255:
                raise ValueError(f'Invalid IPv4 range: {target}')
            ranges.append(range(lo, hi + 1))
        for address in itertools.product(*ranges):
            yield '.'.join(map(str, address))
    else:
        yield str(ipaddress.IPv4Address(target))


def load_targets(source):
    path = Path(source)
    if path.is_file() or source.endswith('.txt'):
        lines = path.read_text().splitlines()
    else:
        lines = [source]
    targets = dict.fromkeys(ip for line in lines
                            for entry in line.split('#', 1)[0].replace(',', ' ').split()
                            for ip in expand_target(entry))
    return list(targets)


def walk(ip, args):
    print(f'SNMP query: {ip}', flush=True)
    destination = Path(f'{ip}.txt')
    temporary = Path(f'{ip}.txt.part')
    try:
        with temporary.open('wb') as output:
            result = subprocess.run(
                ['snmpbulkwalk', '-On', '-t', str(args.timeout), '-r', '1',
                 '-v2c', '-c', args.community, ip, '.1'],
                stdout=output, stderr=subprocess.PIPE, check=False)
        if result.returncode == 0 and temporary.stat().st_size:
            temporary.replace(destination)
            print(f'SNMP SUCCESS: {ip} -> {destination}', flush=True)
            return True
        error = result.stderr.decode('utf-8', errors='replace').strip()
        # Preserve partial responses separately, never as a completed walk.
        if temporary.stat().st_size:
            print(f'SNMP INCOMPLETE: {ip} -> {temporary}: {error}', flush=True)
        else:
            temporary.unlink(missing_ok=True)
            print(f'SNMP FAILED: {ip}: {error or "empty response"}', flush=True)
    except OSError as exc:
        print(f'SNMP ERROR: {ip}: {exc}', flush=True)
    return False


def main():
    name = Path(sys.argv[0]).name
    help_text = f'''Syntax: "{name} target community timeout threads"

-----------------------------------------------------------
example-1:   ./{name} 192.168.0.1 public 2 1
example-2:   ./{name} ipfile.txt public 2 4
example-3:   ./{name} 10.10.10.0/24 public 2 10
example-4:   ./{name} 10.10.10.2-200 public 2 10
example-5:   ./{name} 10.10.9-11.2-200 public 2 10
example-6:   ./{name} '10.10.10.10,10.10.11.0/24' public 2 10
-----------------------------------------------------------
target    : Single IP, CIDR, IP range, mixed targets or target file
community : SNMP community string (e.g. public)
timeout   : Timeout in seconds per request
threads   : Number of concurrent walks
-h, --help: Display this help menu

SNMP walk : SNMPv2c, starting at OID .1
Output    : IPADDRESS.txt (complete), IPADDRESS.txt.part (incomplete)
Target files accept mixed formats, blank lines and # comments.
Requires Python 3 and snmpbulkwalk (sudo apt install snmp).
'''
    if len(sys.argv) == 1 or sys.argv[1:] in (['-h'], ['--help']):
        print(help_text)
        return 0
    parser = argparse.ArgumentParser(usage=f'{name} target community timeout threads')
    parser.add_argument('target', help='IPv4 address, CIDR, octet range, or target file')
    parser.add_argument('community', help='SNMP community string')
    parser.add_argument('timeout', type=float, help='Timeout in seconds per request')
    parser.add_argument('threads', type=int, help='Concurrent walks')
    if len(sys.argv) == 1:
        parser.print_help()
        return
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0 or args.threads < 1:
        parser.error('timeout and threads must be positive')
    try:
        targets = load_targets(args.target)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if not targets:
        parser.error('No targets specified')
    if not shutil.which('snmpbulkwalk'):
        parser.error('snmpbulkwalk not found; install the Net-SNMP client tools')
    print(f'Targets: {len(targets)} | Threads: {args.threads}', flush=True)
    with ThreadPoolExecutor(max_workers=args.threads) as pool:
        successes = sum(pool.map(lambda ip: walk(ip, args), targets))
    print(f'Finished: {successes} successful, {len(targets)-successes} failed or incomplete')


if __name__ == '__main__':
    main()
