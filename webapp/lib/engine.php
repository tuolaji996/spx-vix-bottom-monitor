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
        $lo = $q['low'][$i] ?? null;
        $bar = ['date' => (new DateTimeImmutable('@' . $ts))->setTimezone(spx_tz())->format('Y-m-d'),
                'close' => (float)$c, 'low' => (float)($lo ?? $c), 'raw_low' => $lo === null ? null : (float)$lo,
                'open' => isset($q['open'][$i]) ? (float)$q['open'][$i] : null,
                'high' => isset($q['high'][$i]) ? (float)$q['high'][$i] : null, 'volume' => $q['volume'][$i] ?? null];
        $bars[] = $bar;
    }
    $qt = $meta['regularMarketTime'] ?? null;
    return [
        'symbol' => $symbol, 'source' => 'Yahoo Finance', 'bars' => $bars,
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
function spx_ymd_trading(string $ymd): bool { return spx_is_trading_day(new DateTimeImmutable($ymd, spx_tz())); }

// Same as engine.py normalize(): trading-day bars, live quote folded into its session,
// finality from session date + close time.
function spx_normalize(array $s, DateTimeImmutable $now): array {
    $bars = array_values(array_filter($s['bars'], fn($b) => spx_ymd_trading($b['date'])));
    $price = $s['price'] ?? null; $qt = $s['quote_time'] ?? null;
    if ($price !== null && $qt) {
        $qd = substr($qt, 0, 10);
        if (spx_ymd_trading($qd) && $qd <= $now->format('Y-m-d')) {
            $n = count($bars);
            if ($n && $bars[$n - 1]['date'] === $qd) {
                $bars[$n - 1]['close'] = $price;
                $bars[$n - 1]['low'] = min($bars[$n - 1]['low'], $price);
            } elseif (!$n || $qd > $bars[$n - 1]['date']) {
                $bars[] = ['date' => $qd, 'close' => $price, 'low' => $price];
            }
        }
    }
    if (!$bars) return ['bars' => [], 'done' => []];
    $last = end($bars);
    $final = spx_bar_is_final($last['date'], $now);
    $done = $final ? $bars : array_slice($bars, 0, -1);
    $nd = count($done);
    $prev = $final ? ($nd >= 2 ? $done[$nd - 2]['close'] : null) : ($nd ? $done[$nd - 1]['close'] : null);
    return ['symbol' => $s['symbol'], 'source' => $s['source'] ?? 'Yahoo Finance', 'bars' => $bars, 'done' => $done, 'final' => $final,
        'latest' => $last['close'], 'prev_close' => $prev, 'chg_pct' => spx_pct($last['close'], $prev),
        'quote_time' => $qt, 'last_bar_date' => $last['date'],
        'status' => $final ? 'official_close' : 'intraday_unconfirmed', 'closes' => array_column($done, 'close')];
}

function spx_evaluate(array $data, array $errors, array $zones = [], ?DateTimeImmutable $now = null): array {
    $now ??= spx_now();
    $z = array_merge(SPX_DEFAULT_ZONES, $zones);
    $ind = [];
    foreach (SPX_SYMBOLS as $k => $_) $ind[$k] = !empty($data[$k]) ? spx_normalize($data[$k], $now) : null;
    $missing = [];
    foreach ($ind as $k => $v) if (!$v || !$v['bars']) $missing[] = $k;
    $snap = ['generated_at' => $now->format('Y-m-d\TH:i:sP'), 'session' => spx_session($now), 'errors' => $errors,
             'warnings' => [], 'missing' => $missing, 'zones' => $z,
             'sources' => array_filter(spx_sources(), fn($key) => ($data[$key]['source'] ?? '') !== 'Charles Schwab', ARRAY_FILTER_USE_KEY)];
    if (array_intersect(['spx', 'vix', 'vix3m'], $missing)) {
        return $snap + ['level' => null, 'action' => null, 'ok' => false,
            'summary' => '核心数据缺失，无法评级（不会猜测缺失数据）。 / Core data missing; no rating issued.'];
    }
    ['spx' => $spx, 'vix' => $vix, 'vix3m' => $vix3m, 'vvix' => $vvix, 'dxy' => $dxy] = $ind;

    // term structure: only divide values from the same session
    $vmap = array_column($vix['bars'], 'close', 'date');
    $v3map = array_column($vix3m['bars'], 'close', 'date');
    $common = array_intersect(array_keys($vmap), array_keys($v3map));
    sort($common);
    $rAll = [];
    foreach ($common as $d) if ($v3map[$d]) $rAll[] = [$d, $vmap[$d] / $v3map[$d]];
    if (!$rAll) return $snap + ['level' => null, 'action' => null, 'ok' => false, 'summary' => 'VIX/VIX3M 没有共同交易日数据 / no aligned VIX/VIX3M data'];
    [$rDate, $rNow] = end($rAll);
    $rFinal = spx_bar_is_final($rDate, $now);
    $spreadNow = $vmap[$rDate] - $v3map[$rDate];
    $rh = array_values(array_filter($rAll, fn($x) => spx_bar_is_final($x[0], $now)));
    $prior = array_values(array_filter($rh, fn($x) => $x[0] < $rDate));
    $rPrev = $prior ? end($prior)[1] : null;
    $synced = $vix['last_bar_date'] === $rDate && $vix3m['last_bar_date'] === $rDate;
    if (!$synced) $snap['warnings'][] = "VIX ({$vix['last_bar_date']}) 与 VIX3M ({$vix3m['last_bar_date']}) 最新报价不属于同一交易时段，R 使用共同时段 {$rDate} 的数值。"
        . " / VIX and VIX3M quotes are from different sessions; R uses the last common session {$rDate}.";
    $nr = count($rh);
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
    $state = $rNow > 1 ? 'inverted' : ($rNow == 1 ? 'flat' : 'normal');
    $tsNormal = $state !== 'inverted';
    $prov = !$rFinal && $rNow <= 1 && $streak > 0;
    $durNote = $streak === 0 ? '无倒挂 / no active inversion'
        : ($streak <= 3 ? '1–3 日：快速解除要警惕二次探底 / rapid; watch for a secondary bottom'
        : ($streak <= 10 ? '4–10 日：优先检测窗口 / priority window' : '>10 日：持续性压力 / persistent stress'));
    $beforeLatest = fn($ser) => $ser['final'] ? array_slice($ser['closes'], 0, -1) : $ser['closes'];

    $vv = null;
    if ($vvix && $vvix['bars']) {
        $base = $beforeLatest($vvix); $nb = count($base);
        $w = array_slice($vvix['closes'], -120); sort($w);
        $p75 = $w ? $w[(int)(count($w) * 0.75)] : null;
        $vv = ['latest' => $vvix['latest'], 'prev_close' => $vvix['prev_close'], 'chg_pct' => $vvix['chg_pct'],
               'trend3_pct' => $nb >= 3 ? spx_pct($vvix['latest'], $base[$nb - 3]) : null,
               'p75_120d' => $p75, 'elevated' => $p75 ? $vvix['latest'] > $p75 : null];
    }
    $dx = null;
    if ($dxy && $dxy['bars']) {
        $base = $beforeLatest($dxy); $nb = count($base);
        $dx = ['latest' => $dxy['latest'], 'prev_close' => $dxy['prev_close'], 'chg_pct' => $dxy['chg_pct'],
               'trend3_pct' => $nb >= 3 ? spx_pct($dxy['latest'], $base[$nb - 3]) : null,
               'trend5_pct' => $nb >= 5 ? spx_pct($dxy['latest'], $base[$nb - 5]) : null];
    }

    // SPX structure
    $sb = $spx['bars']; $ns = count($sb);
    $hist = array_slice($sb, 0, -1);
    $p = $spx['latest'];
    $prior20 = array_slice($hist, -20);
    $low20 = $prior20 ? min(array_column($prior20, 'low')) : null;
    $newLow = $low20 !== null && $p < $low20;
    $last3 = array_column(array_slice($sb, -3), 'low');
    $st = max(0, $ns - 13);                              // same as Python sb[-13:-3]
    $prior10 = array_slice($sb, $st, max(0, $ns - 3 - $st));
    $recentNewLow = $prior10 && min($last3) < min(array_column($prior10, 'low'));
    $stabilized = !$recentNewLow && $spx['prev_close'] !== null && $p >= $spx['prev_close'];
    $below = 0;
    $sd = $spx['done'];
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
    $rJump = $rPrev !== null && ($rNow - $rPrev) >= 0.02;
    $vvFall = $vv && ($vv['chg_pct'] ?? 0) < 0 && ($vv['trend3_pct'] ?? 0) < 0;
    $vvRise = $vv && ($vv['chg_pct'] ?? 0) > 0;
    $vvSpike = $vv && ($vv['chg_pct'] ?? 0) >= 10 && $rNow >= 0.95;
    $dxWeak = $dx && ($dx['chg_pct'] ?? 0) < 0 && ($dx['trend3_pct'] ?? 0) < 0;
    $dxStrong = $dx && ($dx['chg_pct'] ?? 0) > 0 && ($dx['trend3_pct'] ?? 0) > 0;
    $inv = number_format((float)$z['invalidation']);

    $positives = [
        $sig('ts_normal', $tsNormal, '期限结构正常 (R ≤ 1)' . ($prov ? '（盘中，未经收盘确认）' : ''),
            'Term structure normal (R ≤ 1)' . ($prov ? ' (intraday, unconfirmed)' : '')),
        $sig('resolved', $recentRes, '近 5 日收盘正式解除倒挂' . ($prioRes ? '（4–10 日优先窗口）' : ''),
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
    elseif ($tsNormal && $streak === 0 && !$prov && $vvFall && $stabilized && !$newLow && $lastRes !== null && $lastRes['sessions_ago'] <= 10) {
        $level = 3; $action = in_array($zone, ['A', 'B', 'D'], true) ? 'add' : 'wait';
    } elseif (!$newLow && ($stabilized || $recentRes) && ($tsNormal || $posN >= 2)) { $level = 2; $action = 'wait'; }
    else { $level = 1; $action = 'wait'; }

    $pick = fn($i) => ['latest' => $i['latest'], 'prev_close' => $i['prev_close'], 'chg_pct' => $i['chg_pct']];
    $quotes = [];
    foreach ($ind as $k => $v) $quotes[$k] = ($v && $v['bars']) ? ['symbol' => $v['symbol'], 'quote_time' => $v['quote_time'],
        'last_bar_date' => $v['last_bar_date'], 'status' => $v['status'], 'source' => $v['source']] : null;

    return $snap + [
        'ok' => true, 'level' => $level, 'level_text' => SPX_LEVEL_TEXT[$level], 'action' => $action, 'action_text' => SPX_ACTION_TEXT[$action],
        'confirmation' => ($rFinal && $spx['final']) ? 'Official Closing Confirmation' : 'Intraday Unconfirmed',
        'term_structure' => ['r' => spx_r($rNow), 'r_date' => $rDate, 'synced' => $synced, 'spread' => spx_r($spreadNow, 2), 'state' => $state,
            'r_prev_close' => spx_r($rPrev), 'inversion_streak' => $streak, 'duration_note' => $durNote,
            'last_resolution' => $lastRes, 'provisional_resolution' => $prov,
            'history' => array_map(fn($x) => ['date' => $x[0], 'r' => round($x[1], 4)], array_slice($rh, -60))],
        'spx' => $pick($spx) + ['low20' => $low20, 'new_low' => $newLow, 'stabilized' => $stabilized, 'zone' => $zone,
            'sessions_below_invalidation' => $below, 'zones_stale' => $stale,
            'history' => array_map(fn($b) => ['date' => $b['date'], 'close' => $b['close']], array_slice($sd, -60))],
        'vix' => $pick($vix), 'vix3m' => $pick($vix3m), 'vvix' => $vv, 'dxy' => $dx,
        'signals' => ['positive' => $positives, 'negative' => $negatives],
        'quotes' => $quotes,
    ];
}

const SPX_CLASS_ALERT = [
    'suspend' => ['⚠ WARNING — 潜在抄底策略失效：暂停机械加仓，重新评估市场条件',
        '⚠ WARNING — Potential Bottom-Buying Strategy Invalidation. Suspend Mechanical Accumulation and Reassess Market Conditions.'],
    'add_A' => ['潜在第一阶段小仓位建仓机会（Scenario A）', 'Potential First-Stage Small Accumulation Opportunity (Scenario A)'],
    'add_B' => ['潜在第二阶段建仓机会（Scenario B）', 'Potential Second-Stage Accumulation Opportunity (Scenario B)'],
    'add_D' => ['趋势确认 — 评估部分仓位回补（Scenario D）', 'Trend Confirmation — Evaluate Partial Position Re-entry (Scenario D)'],
];

function spx_detect_events(?array $prev, array $cur): array {
    if (empty($cur['ok'])) return [];
    $ev = [];
    $ts = $cur['term_structure']; $pts = $prev['term_structure'] ?? [];
    $r = $ts['r']; $pr = $pts['r'] ?? null; $rd = $ts['r_date'];
    $q = $cur['quotes'] ?? [];
    $add = function (string $key, string $zh, string $en) use (&$ev, $cur) {
        $ev[] = ['key' => $key, 'type' => explode(':', $key)[0], 'zh' => $zh, 'en' => $en, 'at' => $cur['generated_at']];
    };
    if ($prev === null) $add("monitor_start:{$cur['generated_at']}", "监控启动，基线评级 Level {$cur['level']}", "Monitor started, baseline Level {$cur['level']}");
    if ($r !== null && $pr !== null) {
        if ($r - $pr >= 0.02) $add(sprintf('r_jump_%.2f:%s', $r, $rd), sprintf('R 上升至 %.3f（较上次可靠观察 +%.3f）', $r, $r - $pr), sprintf('R rose to %.3f (+%.3f)', $r, $r - $pr));
        foreach ([1.05, 1.10, 1.20] as $th) if ($pr <= $th && $th < $r) $add(sprintf('r_cross_%.2f:%s', $th, $rd), sprintf('R 上穿 %.2f（%.3f）', $th, $r), sprintf('R crossed above %.2f (%.3f)', $th, $r));
        if ($pr > 1 && $r <= 1 && $cur['confirmation'] !== 'Official Closing Confirmation')
            $add("intraday_resolution:$rd", sprintf('盘中倒挂解除（R=%.3f，未经收盘确认）', $r), sprintf('Intraday inversion resolution (R=%.3f, unconfirmed)', $r));
        if ($pr <= 1 && $r > 1) $add("re_inversion:$rd", sprintf('期限结构重新倒挂（R=%.3f）', $r), sprintf('Term structure re-inverted (R=%.3f)', $r));
    }
    $lr = $ts['last_resolution'];
    if ($lr && $lr['sessions_ago'] === 0)
        $add("official_resolution:{$lr['date']}", "收盘正式解除倒挂（此前倒挂 {$lr['inversion_days']} 日）", "Inversion officially resolved at close after {$lr['inversion_days']} days");
    $ps = $pts['inversion_streak'] ?? null; $st = $ts['inversion_streak'];
    foreach ([4, 11] as $th) if ($ps !== null && $ps < $th && $th <= $st)
        $add("streak_$th:$rd", "倒挂持续达到第 $th 个交易日（当前 $st 日）", "Inversion reached trading day $th (now $st)");
    $vv = $cur['vvix'];
    if ($vv && ($vv['chg_pct'] ?? 0) >= 10 && $r !== null && $r >= 0.95)
        $add('vvix_spike:' . ($q['vvix']['last_bar_date'] ?? ''), sprintf('VVIX 单日上涨 %.1f%%（期限结构倒挂或接近倒挂）', $vv['chg_pct']), sprintf('VVIX +%.1f%% in a day near/at inversion', $vv['chg_pct']));
    if ($cur['spx']['new_low'])
        $add("spx_new_low:{$q['spx']['last_bar_date']}", 'SPX 跌破近 20 日低点 ' . number_format($cur['spx']['low20'], 2), 'SPX broke the 20-day low ' . number_format($cur['spx']['low20'], 2));
    if ($prev && !empty($prev['ok']) && [($prev['level'] ?? null), ($prev['action'] ?? null)] !== [$cur['level'], $cur['action']]) {
        $k = $cur['action'] === 'suspend' ? 'suspend' : ($cur['action'] === 'add' ? 'add_' . $cur['spx']['zone'] : null);
        [$zh, $en] = SPX_CLASS_ALERT[$k] ?? ['', ''];
        $pl = $prev['level'] ?? ''; $pa = $prev['action'] ?? '';
        $add("class_{$pl}{$pa}_{$cur['level']}{$cur['action']}:{$cur['generated_at']}",
            ($zh ? "$zh。" : '') . "评级变化：Level $pl（{$pa}）→ Level {$cur['level']}（{$cur['action']}）",
            ($en ? "$en " : '') . "Classification: Level $pl ($pa) → Level {$cur['level']} ({$cur['action']})");
    }
    $dx = $cur['dxy'];
    if ($dx && $dx['chg_pct'] !== null && $dx['trend3_pct'] !== null) {
        $risk = $dx['chg_pct'] >= 0.5 && $dx['trend3_pct'] >= 1.0 && ($ts['state'] === 'inverted' || $ts['inversion_streak'] > 0);
        $bottom = $dx['chg_pct'] <= -0.5 && $dx['trend3_pct'] <= -1.0 && $lr !== null && $lr['sessions_ago'] <= 5;
        if ($risk || $bottom)
            $add('dxy_move:' . ($q['dxy']['last_bar_date'] ?? ''),
                sprintf('DXY 单日 %+.2f%%、3 日 %+.2f%%，', $dx['chg_pct'], $dx['trend3_pct']) . ($risk ? '与倒挂同时走强，风险加剧' : '与倒挂解除同时走弱，支持底部判断'),
                sprintf('DXY %+.2f%% (3d %+.2f%%) ', $dx['chg_pct'], $dx['trend3_pct']) . ($risk ? 'strengthening with inversion — risk deteriorating' : 'weakening with resolution — supports bottom case'));
    }
    return $ev;
}

function spx_chart_quote_ready(array $series, DateTimeImmutable $cutoff, DateTimeImmutable $now): bool {
    $time = $series['quote_time'] ?? null;
    if (!is_string($time) || !preg_match('/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/D', $time)) return false;
    try { $quote = (new DateTimeImmutable($time))->setTimezone(spx_tz()); }
    catch (Exception) { return false; }
    return $quote->format('Y-m-d') === $cutoff->format('Y-m-d') && $quote >= $cutoff && $quote <= $now;
}

function spx_chart_price($value): bool {
    return (is_int($value) || is_float($value)) && is_finite($value);
}

function spx_chart_active_signals(array $rows): array {
    $active = [];
    foreach ($rows as $row) {
        if ($row['on']) $active[] = ['key' => $row['key'], 'zh' => $row['zh'], 'en' => $row['en']];
    }
    return $active;
}

function spx_build_chart(array $data, array $zones, DateTimeImmutable $now): array {
    $now = $now->setTimezone(spx_tz());
    $today = $now->format('Y-m-d');
    $maps = [];
    foreach (SPX_SYMBOLS as $key => $_) {
        $maps[$key] = [];
        foreach ($data[$key]['bars'] ?? [] as $bar) {
            $date = $bar['date'] ?? null;
            if (!is_string($date) || !preg_match('/^\d{4}-\d{2}-\d{2}$/D', $date)) continue;
            $session = DateTimeImmutable::createFromFormat('!Y-m-d', $date, spx_tz());
            if ($session && $session->format('Y-m-d') === $date && $date <= $today && spx_is_trading_day($session)) {
                $maps[$key][$date] = $bar;
            }
        }
        $maps[$key] = array_filter($maps[$key], fn($bar) =>
            spx_chart_price($bar['close'] ?? null) && spx_chart_price($bar['low'] ?? null));
        ksort($maps[$key]);
    }

    $equityClose = new DateTimeImmutable($today . ' ' . spx_close_hm($today), spx_tz());
    $verification = $equityClose->modify('+15 minutes');
    $todayFinal = spx_bar_is_final($today, $now) && spx_chart_quote_ready($data['spx'] ?? [], $equityClose, $now);
    $required = ['vix', 'vix3m', 'vvix'];
    $todaySignalReady = $todayFinal;
    foreach ($required as $key) {
        $todaySignalReady = $todaySignalReady && spx_chart_quote_ready($data[$key] ?? [], $verification, $now);
    }

    $candles = [];
    foreach ($maps['spx'] as $date => $bar) {
        if (array_key_exists('raw_low', $bar) && $bar['raw_low'] === null) continue;
        $ohlc = [];
        foreach (['open', 'high', 'low', 'close'] as $key) {
            $value = $bar[$key] ?? null;
            if (!spx_chart_price($value)) continue 2;
            $ohlc[$key] = $value;
        }
        if ($ohlc['low'] > min($ohlc['open'], $ohlc['close']) || $ohlc['high'] < max($ohlc['open'], $ohlc['close'])) continue;
        $candles[] = ['date' => $date] + $ohlc + ['is_final' => $date < $today || $todayFinal, 'signal' => null];
    }

    $sessions = array_slice($candles, -120);
    $spxIndexes = array_flip(array_keys($maps['spx']));
    foreach ($sessions as &$session) {
        $date = $session['date'];
        if ($spxIndexes[$date] < 20 || ($date === $today && !$todaySignalReady)) continue;
        foreach ($required as $key) if (!isset($maps[$key][$date])) continue 2;

        // Replay only the original daily bars visible through this session. Provider live
        // metadata is deliberately absent so it cannot replace a historical close.
        $replay = [];
        foreach ($maps as $key => $bars) {
            if (!isset($bars[$date])) continue;
            $prefix = array_filter($bars, fn($barDate) => $barDate <= $date, ARRAY_FILTER_USE_KEY);
            $replay[$key] = ['symbol' => SPX_SYMBOLS[$key], 'bars' => array_values($prefix)];
        }
        $closeCheck = new DateTimeImmutable($date . ' 17:00', spx_tz());
        if ($date === $today && !spx_chart_quote_ready($data['dxy'] ?? [], $closeCheck, $now)) unset($replay['dxy']);
        $snap = spx_evaluate($replay, [], $zones, min($now, $closeCheck));
        if (!$snap['ok'] || $snap['term_structure']['r_date'] !== $date) continue;
        $session['signal'] = ['level' => $snap['level'], 'action' => $snap['action'], 'zone' => $snap['spx']['zone'],
            'r' => $snap['term_structure']['r'], 'positive' => spx_chart_active_signals($snap['signals']['positive']),
            'negative' => spx_chart_active_signals($snap['signals']['negative'])];
    }
    unset($session);
    return ['source' => $data['spx']['source'] ?? 'Yahoo Finance', 'basis' => 'daily_close_replay', 'sessions' => $sessions];
}

function spx_run(array $zones = []): array {
    [$data, $errors] = spx_fetch_all();
    $now = spx_now();
    $snap = spx_evaluate($data, $errors, $zones, $now);
    $snap['chart'] = spx_build_chart($data, $zones, $now);
    return $snap;
}
