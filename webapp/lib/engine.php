<?php
// PHP port of webapp/engine.py — keep the rules and output shape in sync.
declare(strict_types=1);

const SPX_SYMBOLS = ['spx' => '^GSPC', 'vix' => '^VIX', 'vix3m' => '^VIX3M', 'vvix' => '^VVIX', 'dxy' => 'DX-Y.NYB'];
const SPX_HOLIDAYS = [
    '2026-01-01', '2026-01-19', '2026-02-16', '2026-04-03', '2026-05-25', '2026-06-19',
    '2026-07-03', '2026-09-07', '2026-11-26', '2026-12-25',
    '2027-01-01', '2027-01-18', '2027-02-15', '2027-03-26', '2027-05-31', '2027-06-18',
    '2027-07-05', '2027-09-06', '2027-11-25', '2027-12-24',
];
const SPX_EARLY_CLOSES = ['2026-11-27', '2026-12-24', '2027-11-26'];
const SPX_DEFAULT_ZONES = [
    'reference_date' => '2026-11-09', 'reference_close' => 7549.94,
    'a_low' => 7480, 'a_high' => 7500, 'b_low' => 7350, 'b_high' => 7400,
    'reference_low' => 7350.35, 'invalidation' => 7350, 'd_low' => 7650, 'd_high' => 7680,
];
const SPX_LEVEL_TEXT = [
    1 => ['en' => 'Level 1 — No Reliable Bottom / Elevated Risk', 'zh' => 'Level 1 — 没有可靠底部 / 风险偏高'],
    2 => ['en' => 'Level 2 — Potential Bottom Formation / Confirmation Pending', 'zh' => 'Level 2 — 可能正在筑底 / 等待确认'],
    3 => ['en' => 'Level 3 — Potential Staged Accumulation Window / Not an Absolute Bottom', 'zh' => 'Level 3 — 候选分批建仓窗口 / 不代表绝对底部'],
];
const SPX_ACTION_TEXT = [
    'add' => ['en' => 'Consider a Small Incremental Addition Now', 'zh' => '可以考虑少量加仓'],
    'wait' => ['en' => 'Continue Waiting', 'zh' => '继续等待'],
    'suspend' => ['en' => 'Suspend Accumulation / Potential Strategy Invalidation', 'zh' => '暂停加仓 / 原策略可能失效'],
];

function spx_tz(): DateTimeZone { static $tz; return $tz ??= new DateTimeZone('America/New_York'); }
function spx_now(): DateTimeImmutable { return new DateTimeImmutable('now', spx_tz()); }

function spx_sources(): array {
    $out = [];
    foreach (SPX_SYMBOLS as $k => $s) $out[$k] = 'https://finance.yahoo.com/quote/' . rawurlencode($s);
    $out['dxy'] = 'https://ca.finance.yahoo.com/quote/DX-Y.NYB/';
    return $out;
}

function spx_is_trading_day(DateTimeImmutable $d): bool {
    return (int)$d->format('N') < 6 && !in_array($d->format('Y-m-d'), SPX_HOLIDAYS, true);
}
function spx_close_hm(string $ymd): string { return in_array($ymd, SPX_EARLY_CLOSES, true) ? '13:00' : '16:00'; }

function spx_bar_is_final(string $barDate, DateTimeImmutable $now): bool {
    $today = $now->format('Y-m-d');
    if ($barDate < $today) return true;
    if ($barDate > $today) return false;
    $end = new DateTimeImmutable($today . ' ' . spx_close_hm($today), spx_tz());
    return $now >= $end->modify('+15 minutes');
}

function spx_session(DateTimeImmutable $now): string {
    if (!spx_is_trading_day($now)) return 'closed (holiday/weekend)';
    $hm = $now->format('H:i'); $ymd = $now->format('Y-m-d');
    if ($hm < '09:30') return 'pre-market';
    if ($hm < spx_close_hm($ymd)) return 'open' . (in_array($ymd, SPX_EARLY_CLOSES, true) ? ' (early close 13:00 ET)' : '');
    return 'closed';
}

function spx_http_get(string $url, int $timeout = 20): string {
    if (function_exists('curl_init')) {
        $ch = curl_init($url);
        curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => $timeout, CURLOPT_FOLLOWLOCATION => true,
            CURLOPT_USERAGENT => 'Mozilla/5.0 (spx-vix-bottom-monitor)']);
        $body = curl_exec($ch);
        $code = curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
        $err = curl_error($ch);
        if ($body === false || $code >= 400) throw new RuntimeException("HTTP $code $err");
        return (string)$body;
    }
    $ctx = stream_context_create(['http' => ['timeout' => $timeout, 'header' => "User-Agent: Mozilla/5.0 (spx-vix-bottom-monitor)\r\n"]]);
    $body = @file_get_contents($url, false, $ctx);
    if ($body === false) throw new RuntimeException('fetch failed (enable curl or allow_url_fopen)');
    return $body;
}

function spx_fetch_series(string $symbol): array {
    $url = 'https://query1.finance.yahoo.com/v8/finance/chart/' . rawurlencode($symbol) . '?range=6mo&interval=1d';
    $j = json_decode(spx_http_get($url), true);
    $res = $j['chart']['result'][0] ?? null;
    if (!$res) throw new RuntimeException('no chart result');
    $meta = $res['meta']; $q = $res['indicators']['quote'][0];
    $bars = [];
    foreach ($res['timestamp'] ?? [] as $i => $ts) {
        $c = $q['close'][$i] ?? null;
        if ($c === null) continue;
        $lo = $q['low'][$i] ?? $c;
        $bars[] = ['date' => (new DateTimeImmutable('@' . $ts))->setTimezone(spx_tz())->format('Y-m-d'),
                   'close' => (float)$c, 'low' => (float)$lo];
    }
    $qt = $meta['regularMarketTime'] ?? null;
    return [
        'symbol' => $symbol, 'bars' => $bars,
        'price' => isset($meta['regularMarketPrice']) ? (float)$meta['regularMarketPrice'] : null,
        'quote_time' => $qt ? (new DateTimeImmutable('@' . $qt))->setTimezone(spx_tz())->format('c') : null,
    ];
}

function spx_fetch_all(): array {
    $data = []; $errors = [];
    foreach (SPX_SYMBOLS as $k => $s) {
        try { $data[$k] = spx_fetch_series($s); }
        catch (Throwable $e) { $data[$k] = null; $errors[] = "$s: " . $e->getMessage(); }
    }
    return [$data, $errors];
}

function spx_pct(?float $a, ?float $b): ?float { return ($a === null || !$b) ? null : ($a / $b - 1) * 100; }
function spx_r(?float $x, int $n = 4): ?float { return $x === null ? null : round($x, $n); }

function spx_evaluate(array $data, array $errors, array $zones = [], ?DateTimeImmutable $now = null): array {
    $now ??= spx_now();
    $z = array_merge(SPX_DEFAULT_ZONES, $zones);
    $missing = [];
    foreach ($data as $k => $v) if (!$v || !$v['bars']) $missing[] = $k;
    $snap = ['generated_at' => $now->format('Y-m-d\TH:i:sP'), 'session' => spx_session($now), 'errors' => $errors,
             'missing' => $missing, 'zones' => $z, 'sources' => spx_sources()];
    if (array_intersect(['spx', 'vix', 'vix3m'], $missing)) {
        return $snap + ['level' => null, 'action' => null, 'ok' => false,
            'summary' => '核心数据缺失，无法评级（不会猜测缺失数据）。 / Core data missing; no rating issued.'];
    }

    $ind = [];
    foreach (SPX_SYMBOLS as $k => $_) {
        $s = $data[$k] ?? null;
        if (!$s || !$s['bars']) { $ind[$k] = null; continue; }
        $done = array_values(array_filter($s['bars'], fn($b) => spx_bar_is_final($b['date'], $now)));
        $latest = $s['price'] ?? end($s['bars'])['close'];
        $final = count($done) === count($s['bars']);
        $n = count($done);
        $prev = (!$final && $n >= 1) ? $done[$n - 1]['close'] : ($n >= 2 ? $done[$n - 2]['close'] : null);
        $ind[$k] = ['symbol' => $s['symbol'], 'latest' => $latest, 'prev_close' => $prev, 'chg_pct' => spx_pct($latest, $prev),
            'quote_time' => $s['quote_time'], 'last_bar_date' => end($s['bars'])['date'],
            'status' => $final ? 'official_close' : 'intraday_unconfirmed', 'done' => $done,
            'closes' => array_column($done, 'close')];
    }
    ['spx' => $spx, 'vix' => $vix, 'vix3m' => $vix3m, 'vvix' => $vvix, 'dxy' => $dxy] = $ind;

    // term structure
    $v3 = array_column($vix3m['done'], 'close', 'date');
    $rh = [];
    foreach ($vix['done'] as $b) if (!empty($v3[$b['date']])) $rh[] = [$b['date'], $b['close'] / $v3[$b['date']]];
    $rNow = ($vix['latest'] && $vix3m['latest']) ? $vix['latest'] / $vix3m['latest'] : null;
    $spreadNow = $rNow !== null ? $vix['latest'] - $vix3m['latest'] : null;
    $nr = count($rh);
    $rPrev = $nr ? $rh[$nr - 1][1] : null;
    $liveFinal = $vix['status'] === 'official_close' && $vix3m['status'] === 'official_close';
    if ($liveFinal && $nr >= 2) $rPrev = $rh[$nr - 2][1];
    $streak = 0;
    for ($i = $nr - 1; $i >= 0 && $rh[$i][1] > 1; $i--) $streak++;
    $lastRes = null;
    for ($i = $nr - 1; $i > 0; $i--) {
        if ($rh[$i][1] <= 1 && $rh[$i - 1][1] > 1) {
            $n = 0; for ($j = $i - 1; $j >= 0 && $rh[$j][1] > 1; $j--) $n++;
            $lastRes = ['date' => $rh[$i][0], 'inversion_days' => $n, 'sessions_ago' => $nr - 1 - $i];
            break;
        }
    }
    $state = $rNow === null ? 'unknown' : ($rNow > 1 ? 'inverted' : ($rNow == 1 ? 'flat' : 'normal'));
    $prov = !$liveFinal && $rNow !== null && $rNow <= 1 && $rPrev !== null && $rPrev > 1;
    $durNote = $streak === 0 ? '无倒挂 / no active inversion'
        : ($streak <= 3 ? '1–3 日：快速解除要警惕二次探底 / rapid; watch for a secondary bottom'
        : ($streak <= 10 ? '4–10 日：优先检测窗口 / priority window' : '>10 日：持续性压力 / persistent stress'));

    // VVIX
    $vv = null;
    if ($vvix) {
        $c = $vvix['closes'];
        $base = $vvix['status'] === 'official_close' ? array_slice($c, 0, -1) : $c;
        $ref3 = count($base) >= 3 ? $base[count($base) - 3] : null;
        $w = array_slice($c, -120); sort($w);
        $p75 = $w ? $w[(int)(count($w) * 0.75)] : null;
        $vv = ['latest' => $vvix['latest'], 'prev_close' => $vvix['prev_close'], 'chg_pct' => $vvix['chg_pct'],
               'trend3_pct' => spx_pct($vvix['latest'], $ref3), 'p75_120d' => $p75, 'elevated' => $p75 ? $vvix['latest'] > $p75 : null];
    }
    // DXY
    $dx = null;
    if ($dxy) {
        $c = $dxy['closes'];
        $base = $dxy['status'] === 'official_close' ? array_slice($c, 0, -1) : $c;
        $nb = count($base);
        $dx = ['latest' => $dxy['latest'], 'prev_close' => $dxy['prev_close'], 'chg_pct' => $dxy['chg_pct'],
               'trend3_pct' => $nb >= 3 ? spx_pct($dxy['latest'], $base[$nb - 3]) : null,
               'trend5_pct' => $nb >= 5 ? spx_pct($dxy['latest'], $base[$nb - 5]) : null];
    }

    // SPX structure
    $sd = $spx['done'];
    $hist = $spx['status'] === 'official_close' ? array_slice($sd, 0, -1) : $sd;
    $prior20 = array_slice($hist, -20);
    $low20 = $prior20 ? min(array_column($prior20, 'low')) : null;
    $p = $spx['latest'];
    $newLow = $low20 !== null && $p < $low20;
    $last3 = array_column(array_slice($sd, -3), 'low');
    $ns = count($sd); $st = max(0, $ns - 13);           // same as Python sd[-13:-3]
    $prior10 = array_slice($sd, $st, max(0, $ns - 3 - $st));
    $recentNewLow = $prior10 && min(array_merge($last3, [$p])) < min(array_column($prior10, 'low'));
    $stabilized = !$recentNewLow && $spx['prev_close'] !== null && $p >= $spx['prev_close'];
    $below = 0;
    for ($i = count($sd) - 1; $i >= 0 && $sd[$i]['close'] < $z['invalidation']; $i--) $below++;
    if ($p < $z['invalidation']) $zone = 'C';
    elseif ($p >= $z['b_low'] && $p <= $z['b_high']) $zone = 'B';
    elseif ($p >= $z['a_low'] && $p <= $z['a_high']) $zone = 'A';
    elseif ($p >= $z['d_low'] && $p <= $z['d_high']) $zone = 'D';
    elseif ($p > $z['d_high']) $zone = 'above_D';
    else $zone = 'between';
    $stale = $below >= 5 || $p > $z['d_high'] * 1.03;

    $sig = fn($key, $on, $zh, $en) => ['key' => $key, 'on' => (bool)$on, 'zh' => $zh, 'en' => $en];
    $recentRes = $lastRes !== null && $lastRes['sessions_ago'] <= 5;
    $prioRes = $recentRes && $lastRes['inversion_days'] >= 4 && $lastRes['inversion_days'] <= 10;
    $rJump = $rNow !== null && $rPrev !== null && ($rNow - $rPrev) >= 0.02;
    $vvFall = $vv && ($vv['chg_pct'] ?? 0) < 0 && ($vv['trend3_pct'] ?? 0) < 0;
    $vvRise = $vv && ($vv['chg_pct'] ?? 0) > 0;
    $vvSpike = $vv && ($vv['chg_pct'] ?? 0) >= 10 && $rNow !== null && $rNow >= 0.95;
    $dxWeak = $dx && ($dx['chg_pct'] ?? 0) < 0 && ($dx['trend3_pct'] ?? 0) < 0;
    $dxStrong = $dx && ($dx['chg_pct'] ?? 0) > 0 && ($dx['trend3_pct'] ?? 0) > 0;
    $tsNormal = in_array($state, ['normal', 'flat'], true);
    $inv = number_format((float)$z['invalidation']);

    $positives = [
        $sig('ts_normal', $tsNormal, '期限结构正常 (R ≤ 1)' . ($prov ? '（盘中，未经收盘确认）' : ''),
            'Term structure normal (R ≤ 1)' . ($prov ? ' (intraday, unconfirmed)' : '')),
        $sig('resolved', $recentRes && !$prov, '近 5 日收盘正式解除倒挂' . ($prioRes ? '（4–10 日优先窗口）' : ''),
            'Inversion officially resolved at a close in last 5 sessions' . ($prioRes ? ' (4–10 day window)' : '')),
        $sig('vvix_fall', $vvFall, 'VVIX 当日与 3 日趋势均回落', 'VVIX falling (1-day and 3-day)'),
        $sig('spx_stable', $stabilized, 'SPX 企稳（3 日内无 10 日新低且不低于前收）', 'SPX stabilizing (no 10-day low in 3 sessions, ≥ prev close)'),
        $sig('dxy_weak', $dxWeak, 'DXY 走弱（当日与 3 日）', 'DXY weakening (1-day and 3-day)'),
    ];
    $negatives = [
        $sig('inverted', $state === 'inverted' || $streak > 0, "收盘倒挂 (R > 1) 已连续 {$streak} 个完整交易日", "Closing inversion (R > 1) for {$streak} completed sessions"),
        $sig('r_jump', $rJump, 'R 较前一收盘上升 ≥ 0.02', 'R up ≥ 0.02 vs previous close'),
        $sig('vvix_rise', $vvRise, 'VVIX 上升' . ($vvSpike ? '（单日 ≥10%）' : ''), 'VVIX rising' . ($vvSpike ? ' (≥10% day)' : '')),
        $sig('vvix_elevated', $vv && $vv['elevated'], 'VVIX 高于近 120 日 75 分位', 'VVIX above 120-day 75th percentile'),
        $sig('spx_new_low', $newLow, 'SPX 跌破近 20 日低点', 'SPX broke the 20-day low'),
        $sig('below_invalidation', $p < $z['invalidation'], "SPX 低于失效线 $inv", "SPX below invalidation $inv"),
        $sig('dxy_strong', $dxStrong, 'DXY 走强（当日与 3 日）', 'DXY strengthening (1-day and 3-day)'),
    ];
    $posN = count(array_filter($positives, fn($s) => $s['on']));

    $invalid = $p < $z['invalidation'] || ($newLow && ($vvRise || ($state === 'inverted' && $rJump)));
    if ($invalid) { $level = 1; $action = 'suspend'; }
    elseif ($tsNormal && $vvFall && $stabilized && !$newLow && $lastRes !== null && $lastRes['sessions_ago'] <= 10) {
        $level = 3; $action = in_array($zone, ['A', 'B', 'D'], true) ? 'add' : 'wait';
    } elseif ($tsNormal || $posN >= 2) { $level = 2; $action = 'wait'; }
    else { $level = 1; $action = 'wait'; }

    $pick = fn($i) => ['latest' => $i['latest'], 'prev_close' => $i['prev_close'], 'chg_pct' => $i['chg_pct']];
    $quotes = [];
    foreach ($ind as $k => $v) $quotes[$k] = $v ? ['symbol' => $v['symbol'], 'quote_time' => $v['quote_time'],
        'last_bar_date' => $v['last_bar_date'], 'status' => $v['status']] : null;

    return $snap + [
        'ok' => true, 'level' => $level, 'level_text' => SPX_LEVEL_TEXT[$level], 'action' => $action, 'action_text' => SPX_ACTION_TEXT[$action],
        'confirmation' => $liveFinal ? 'Official Closing Confirmation' : 'Intraday Unconfirmed',
        'term_structure' => ['r' => spx_r($rNow), 'spread' => spx_r($spreadNow, 2), 'state' => $state, 'r_prev_close' => spx_r($rPrev),
            'inversion_streak' => $streak, 'duration_note' => $durNote, 'last_resolution' => $lastRes, 'provisional_resolution' => $prov,
            'history' => array_map(fn($x) => ['date' => $x[0], 'r' => round($x[1], 4)], array_slice($rh, -60))],
        'spx' => $pick($spx) + ['low20' => $low20, 'new_low' => $newLow, 'stabilized' => $stabilized, 'zone' => $zone,
            'sessions_below_invalidation' => $below, 'zones_stale' => $stale,
            'history' => array_map(fn($b) => ['date' => $b['date'], 'close' => $b['close']], array_slice($sd, -60))],
        'vix' => $pick($vix), 'vix3m' => $pick($vix3m), 'vvix' => $vv, 'dxy' => $dx,
        'signals' => ['positive' => $positives, 'negative' => $negatives],
        'quotes' => $quotes,
    ];
}

function spx_detect_events(?array $prev, array $cur): array {
    if (empty($cur['ok'])) return [];
    $ev = []; $day = substr($cur['generated_at'], 0, 10);
    $ts = $cur['term_structure']; $pts = $prev['term_structure'] ?? [];
    $r = $ts['r']; $pr = $pts['r'] ?? null;
    $add = function ($key, $zh, $en) use (&$ev, $day, $cur) {
        $ev[] = ['key' => "$key:$day", 'type' => $key, 'zh' => $zh, 'en' => $en, 'at' => $cur['generated_at']];
    };
    if ($prev === null) $add('monitor_start', "监控启动，基线评级 Level {$cur['level']}", "Monitor started, baseline Level {$cur['level']}");
    if ($r !== null && $pr !== null) {
        if ($r - $pr >= 0.02) $add('r_jump_' . round($r, 2), sprintf('R 上升至 %.3f（较上次可靠观察 +%.3f）', $r, $r - $pr), sprintf('R rose to %.3f (+%.3f)', $r, $r - $pr));
        foreach ([1.05, 1.10, 1.20] as $th) if ($pr <= $th && $th < $r) $add(sprintf('r_cross_%.2f', $th), sprintf('R 上穿 %.2f（%.3f）', $th, $r), sprintf('R crossed above %.2f (%.3f)', $th, $r));
        if ($pr > 1 && $r <= 1 && $cur['confirmation'] !== 'Official Closing Confirmation')
            $add('intraday_resolution', sprintf('盘中倒挂解除（R=%.3f，未经收盘确认）', $r), sprintf('Intraday inversion resolution (R=%.3f, unconfirmed)', $r));
        if ($pr <= 1 && $r > 1) $add('re_inversion', sprintf('期限结构重新倒挂（R=%.3f）', $r), sprintf('Term structure re-inverted (R=%.3f)', $r));
    }
    $lr = $ts['last_resolution'];
    if ($lr && $lr['sessions_ago'] === 0 && $lr != ($pts['last_resolution'] ?? null))
        $ev[] = ['key' => "official_resolution:{$lr['date']}", 'type' => 'official_resolution',
            'zh' => "收盘正式解除倒挂（此前倒挂 {$lr['inversion_days']} 日）", 'en' => "Inversion officially resolved at close after {$lr['inversion_days']} days", 'at' => $cur['generated_at']];
    if (in_array($ts['inversion_streak'], [4, 11], true) && ($pts['inversion_streak'] ?? null) !== $ts['inversion_streak'])
        $add("streak_{$ts['inversion_streak']}", "倒挂持续达到第 {$ts['inversion_streak']} 个交易日", "Inversion reached trading day {$ts['inversion_streak']}");
    $vv = $cur['vvix'];
    if ($vv && ($vv['chg_pct'] ?? 0) >= 10 && $r !== null && $r >= 0.95)
        $add('vvix_spike', sprintf('VVIX 单日上涨 %.1f%%（期限结构倒挂或接近倒挂）', $vv['chg_pct']), sprintf('VVIX +%.1f%% in a day near/at inversion', $vv['chg_pct']));
    if ($cur['spx']['new_low'])
        $add('spx_new_low', 'SPX 跌破近 20 日低点 ' . number_format($cur['spx']['low20'], 2), 'SPX broke the 20-day low ' . number_format($cur['spx']['low20'], 2));
    if ($prev && !empty($prev['ok']) && ($prev['level'] ?? null) !== $cur['level'])
        $add("level_{$prev['level']}_to_{$cur['level']}", "市场评级变化：Level {$prev['level']} → Level {$cur['level']}", "Classification changed: Level {$prev['level']} → Level {$cur['level']}");
    $dx = $cur['dxy'];
    if ($dx && abs($dx['chg_pct'] ?? 0) >= 0.5) {
        $against = ($dx['chg_pct'] > 0 && $ts['state'] === 'inverted') || ($dx['chg_pct'] < 0 && $ts['state'] !== 'inverted');
        if ($against) $add('dxy_move', sprintf('DXY 单日 %+.2f%%，与波动率信号同向，强化当前判断', $dx['chg_pct']), sprintf('DXY %+.2f%% reinforces the volatility read', $dx['chg_pct']));
    }
    return $ev;
}

function spx_run(array $zones = []): array {
    [$data, $errors] = spx_fetch_all();
    return spx_evaluate($data, $errors, $zones);
}
