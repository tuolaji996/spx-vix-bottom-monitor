<?php
// JSON API for the PHP deployment (same actions as webapp/server.py).
//   GET  api.php?action=status|events|settings|ai_log|health
//   POST api.php?action=settings|scan|ai|test_webhook   (needs X-Requested-With + admin token)
// Scheduled scans: add cron.php to crontab (see README).
declare(strict_types=1);
require __DIR__ . '/lib/engine.php';
require __DIR__ . '/lib/ai.php';
@include __DIR__ . '/config.php';   // optional: define('ADMIN_TOKEN', '...'); define('DATA_DIR', '...');

const SPX_CACHE_SECONDS = 60;
function spx_data_dir(): string {
    $d = defined('DATA_DIR') ? DATA_DIR : __DIR__ . '/data';
    if (!is_dir($d)) {
        @mkdir($d, 0700, true);
        @file_put_contents("$d/.htaccess", "Require all denied\nDeny from all\n");
        @file_put_contents("$d/index.html", '');
    }
    return $d;
}
// Data files are stored as <name>.php starting with an exit guard, so even a web server
// that ignores .htaccess (nginx, php -S) never serves API keys or alert history.
const SPX_GUARD = "<?php exit; ?>\n";
const SPX_REPO = 'tuolaji996/spx-vix-bottom-monitor';

function spx_version(): string {
    $v = @file_get_contents(__DIR__ . '/VERSION');
    return $v === false ? '0.0.0' : trim($v);
}

function spx_vtuple(string $v): array {
    $p = array_map(fn($x) => (int)preg_replace('/\D/', '', $x) ?: 0, explode('.', ltrim(trim($v), 'vV')));
    return array_slice(array_pad($p, 3, 0), 0, 3);
}

/** Check-only on PHP hosting: shows a banner + download link. Cached 6 h (60 s with refresh). */
function spx_check_update(bool $force): array {
    $cache = spx_load('update_cache.json', []);
    $ttl = $force ? 60 : 6 * 3600;
    if (!isset($cache['at']) || time() - $cache['at'] >= $ttl) {
        $info = ['error' => null, 'latest' => $cache['info']['latest'] ?? null];
        $ch = curl_init('https://api.github.com/repos/' . SPX_REPO . '/releases/latest');
        curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 15,
            CURLOPT_HTTPHEADER => ['User-Agent: spx-bottom-monitor-updater', 'Accept: application/vnd.github+json']]);
        $out = curl_exec($ch); $code = curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
        $j = ($out !== false && $code === 200) ? json_decode($out, true) : null;
        if (is_array($j) && isset($j['tag_name'])) {
            $info['latest'] = ['tag' => $j['tag_name'], 'name' => $j['name'] ?: $j['tag_name'], 'url' => $j['html_url'] ?? null,
                'published_at' => $j['published_at'] ?? null, 'notes' => function_exists('mb_substr') ? mb_substr((string)($j['body'] ?? ''), 0, 3000) : (string)($j['body'] ?? '')];
        } else {
            $info['error'] = 'update check failed: HTTP ' . $code;
        }
        $info['checked_at'] = date('c');
        $cache = ['at' => time(), 'info' => $info];
        spx_save('update_cache.json', $cache);
    }
    $info = $cache['info']; $cur = spx_version(); $latest = $info['latest'] ?? null;
    return $info + ['current' => $cur, 'kind' => 'php', 'repo' => 'https://github.com/' . SPX_REPO,
        'available' => $latest && spx_vtuple($latest['tag']) > spx_vtuple($cur), 'can_apply' => false];
}

function spx_load(string $name, $default) {
    $f = spx_data_dir() . "/$name.php";
    if (!is_file($f)) return $default;
    $raw = (string)file_get_contents($f);
    if (str_starts_with($raw, SPX_GUARD)) $raw = substr($raw, strlen(SPX_GUARD));
    $j = json_decode($raw, true);
    return $j ?? $default;
}
function spx_save(string $name, $obj): void {
    $f = spx_data_dir() . "/$name.php";
    $tmp = substr($f, 0, -4) . '.tmp.php';   // keep a .php suffix so a crash never leaves a raw file
    file_put_contents($tmp, SPX_GUARD . json_encode($obj, JSON_UNESCAPED_UNICODE | JSON_PRETTY_PRINT), LOCK_EX);
    @chmod($tmp, 0600);
    rename($tmp, $f);
}
function spx_with_lock(callable $fn) {
    $fp = fopen(spx_data_dir() . '/lock.php', 'c');
    flock($fp, LOCK_EX);
    try { return $fn(); } finally { flock($fp, LOCK_UN); fclose($fp); }
}
function spx_settings(): array {
    $s = array_merge(['provider' => '', 'api_key' => '', 'model' => '', 'base_url' => '', 'language' => 'zh',
        'ai_on_alert' => false, 'webhook_url' => '', 'auto_update' => true, 'zones' => SPX_DEFAULT_ZONES], spx_load('settings.json', []));
    $s['zones'] = array_merge(SPX_DEFAULT_ZONES, $s['zones'] ?? []);
    return $s;
}
function spx_public_settings(): array {
    $s = spx_settings();
    $s['api_key'] = $s['api_key'] ? str_repeat('•', 8) . substr($s['api_key'], -4) : '';
    $s['webhook_url'] = $s['webhook_url'] ? '(set)' : '';
    return $s;
}
function spx_snapshot(bool $force = false): array {
    $c = spx_load('cache.json', null);
    if (!$force && $c && time() - ($c['at'] ?? 0) < SPX_CACHE_SECONDS) return $c['snap'];
    $snap = spx_run(spx_settings()['zones']);
    spx_save('cache.json', ['at' => time(), 'snap' => $snap]);
    return $snap;
}
function spx_http_url(string $u): bool { return $u === '' || str_starts_with($u, 'http://') || str_starts_with($u, 'https://'); }
function spx_fmt($x, int $n = 2): string { return $x === null ? '—' : number_format((float)$x, $n); }
function spx_alert_text(array $s, array $events, string $lang): string {
    if (empty($s['ok'])) return 'SPX monitor: data unavailable — ' . implode('; ', $s['errors'] ?? []);
    if (!in_array($lang, ['zh', 'en'], true)) $lang = 'zh';
    $ts = $s['term_structure']; $spx = $s['spx'];
    $lines = ["【{$s['level_text'][$lang]}】", "Action: {$s['action_text'][$lang]}",
        'Trigger: ' . implode(' | ', array_map(fn($e) => $e[$lang], $events)),
        'SPX ' . spx_fmt($spx['latest']) . ' (' . spx_fmt($spx['chg_pct']) . '%) · R ' . spx_fmt($ts['r'], 3) . ' · Spread ' . spx_fmt($ts['spread']) . ($lang === 'zh' ? " · 倒挂 {$ts['inversion_streak']} 日" : " · inversion {$ts['inversion_streak']}d")];
    if ($s['vvix']) $lines[] = 'VVIX ' . spx_fmt($s['vvix']['latest']) . ' (' . spx_fmt($s['vvix']['chg_pct']) . '%, 3d ' . spx_fmt($s['vvix']['trend3_pct']) . '%)';
    if ($s['dxy']) $lines[] = 'DXY ' . spx_fmt($s['dxy']['latest'], 3) . ' (' . spx_fmt($s['dxy']['chg_pct']) . '%, 3d ' . spx_fmt($s['dxy']['trend3_pct']) . '%, 5d ' . spx_fmt($s['dxy']['trend5_pct']) . '%)';
    $lines[] = "{$s['confirmation']} · {$s['generated_at']} ET · Yahoo Finance";
    return implode("\n", $lines);
}
function spx_notify(string $text): bool {   // true when delivered or no webhook configured
    $url = spx_settings()['webhook_url'];
    if (!$url) return true;
    if (!spx_http_url($url)) { error_log('webhook skipped: only http(s) URLs are allowed'); return false; }
    try { spx_post_json($url, ['text' => $text, 'content' => mb_substr($text, 0, 1900)], [], 15); return true; }
    catch (Throwable $e) { error_log('webhook failed: ' . $e->getMessage()); return false; }
}
function spx_run_ai(array $snap, array $events): array {
    $cfg = spx_settings();
    $entry = ['at' => spx_now()->format('Y-m-d\TH:i:sP'), 'provider' => $cfg['provider'],
        'model' => $cfg['model'] ?: (SPX_DEFAULT_MODELS[$cfg['provider']] ?? ''), 'level' => $snap['level'] ?? null];
    try { $entry['text'] = spx_ai_analyze($cfg, $snap, $events); }
    catch (Throwable $e) { $entry['error'] = $e->getMessage(); }
    spx_with_lock(function () use ($entry) {
        $log = spx_load('ai_log.json', []); $log[] = $entry; spx_save('ai_log.json', array_slice($log, -30));
    });
    return $entry;
}
function spx_scan(string $reason = 'manual'): array {
    $snap = spx_snapshot(true);
    $new = spx_with_lock(function () use ($snap, $reason) {
        $state = spx_load('state.json', []);
        if (!is_array($state)) $state = [];
        $state += ['last' => null, 'sent' => [], 'events' => [], 'pending' => []];
        $new = array_values(array_filter(spx_detect_events($state['last'], $snap), fn($e) => !in_array($e['key'], $state['sent'], true)));
        if (!empty($snap['ok'])) $state['last'] = array_intersect_key($snap, array_flip(['ok', 'level', 'action', 'term_structure', 'generated_at', 'confirmation']));
        foreach ($new as &$e) { $e['level'] = $snap['level'] ?? null; $e['reason'] = $reason; } unset($e);
        $state['sent'] = array_slice(array_merge($state['sent'], array_column($new, 'key')), -500);
        $state['events'] = array_slice(array_merge($state['events'], $new), -200);
        $state['last_scan'] = ['at' => $snap['generated_at'], 'reason' => $reason, 'new_events' => count($new)];
        $toSend = array_slice(array_merge($state['pending'], $new), -50);   // undelivered alerts retry next scan
        spx_save('state.json', $state);
        return [$new, $state, $toSend];
    });
    [$new, $state, $toSend] = [$new[0] ?? [], $new[1] ?? [], $new[2] ?? []];
    $result = ['snapshot' => $snap, 'new_events' => $new];
    if ($toSend && !empty($snap['ok'])) {   // on a data outage keep alerts queued
        $cfg = spx_settings();
        $text = spx_alert_text($snap, $toSend, $cfg['language'] ?? 'zh');
        if ($new && !empty($cfg['ai_on_alert']) && $cfg['provider']) {
            $entry = spx_run_ai($snap, $state['events']);
            $result['ai'] = $entry;
            if (!empty($entry['text'])) $text .= "\n\n" . $entry['text'];
        }
        $delivered = spx_notify($text);
        spx_with_lock(function () use ($delivered, $toSend) {
            $st = spx_load('state.json', []); $st['pending'] = $delivered ? [] : $toSend; spx_save('state.json', $st);
        });
        $result['delivered'] = $delivered;
    }
    return $result;
}

// ------------------------------------------------------------------ HTTP
if (PHP_SAPI === 'cli') return;   // included by cron.php

function spx_out(int $code, array $body): void {
    http_response_code($code);
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    header('X-Content-Type-Options: nosniff');
    echo json_encode($body, JSON_UNESCAPED_UNICODE);
    exit;
}

$action = $_GET['action'] ?? 'status';
$adminToken = defined('ADMIN_TOKEN') ? trim((string)ADMIN_TOKEN) : '';
if (in_array(strtolower($adminToken), ['change-me', 'change-me-to-a-long-random-string', 'changeme', 'password'], true)) $adminToken = '';
// "local" = a loopback client that did not come through a proxy/tunnel and uses a loopback Host name
$hostName = strtolower(preg_replace('/:\d+$/', '', (string)($_SERVER['HTTP_HOST'] ?? '')));
$local = in_array($_SERVER['REMOTE_ADDR'] ?? '', ['127.0.0.1', '::1'], true)
    && empty($_SERVER['HTTP_X_FORWARDED_FOR']) && empty($_SERVER['HTTP_FORWARDED']) && empty($_SERVER['HTTP_X_REAL_IP'])
    && in_array($hostName, ['127.0.0.1', 'localhost', '[::1]'], true);

try {
    if ($_SERVER['REQUEST_METHOD'] === 'GET') {
        switch ($action) {
            case 'status':
                $st = spx_load('state.json', []);
                spx_out(200, ['snapshot' => spx_snapshot(), 'last_scan' => $st['last_scan'] ?? null, 'backend' => 'php', 'version' => spx_version(),
                    'admin_required' => $adminToken !== '' || !$local, 'pending_alerts' => count($st['pending'] ?? [])]);
            case 'events': spx_out(200, ['events' => array_reverse(spx_load('state.json', [])['events'] ?? [])]);
            case 'settings': spx_out(200, ['settings' => spx_public_settings(), 'default_models' => SPX_DEFAULT_MODELS]);
            case 'ai_log': spx_out(200, ['log' => array_reverse(spx_load('ai_log.json', []))]);
            case 'health': spx_out(200, ['ok' => true, 'version' => spx_version()]);
            case 'version': spx_out(200, spx_check_update(($_GET['refresh'] ?? '') === '1'));
        }
        spx_out(404, ['error' => 'unknown action']);
    }
    if ($_SERVER['REQUEST_METHOD'] !== 'POST') spx_out(405, ['error' => 'method not allowed']);
    if (($_SERVER['HTTP_X_REQUESTED_WITH'] ?? '') !== 'spx-monitor') spx_out(401, ['error' => 'missing X-Requested-With header']);
    if ($adminToken !== '') {
        if (!hash_equals($adminToken, (string)($_SERVER['HTTP_X_ADMIN_TOKEN'] ?? ''))) spx_out(401, ['error' => 'admin token required']);
    } elseif (!$local) {
        spx_out(401, ['error' => 'set ADMIN_TOKEN in webapp/config.php (not the example value) to enable changes on a public server or behind a proxy']);
    }
    $raw = file_get_contents('php://input');
    if (strlen((string)$raw) > 1000000) spx_out(413, ['error' => 'too large']);
    $body = json_decode($raw ?: '{}', true);
    if (!is_array($body)) spx_out(400, ['error' => 'bad json']);

    switch ($action) {
        case 'settings':
            $err = spx_with_lock(function () use ($body) {
                $cur = spx_settings();
                $oldTarget = [$cur['provider'], $cur['base_url']];
                foreach (['provider', 'model', 'base_url', 'language', 'webhook_url'] as $k)
                    if (isset($body[$k]) && is_string($body[$k]) && $body[$k] !== '(set)') $cur[$k] = trim($body[$k]);
                if ($cur['provider'] !== '' && !array_key_exists($cur['provider'], SPX_DEFAULT_MODELS)) return 'unknown provider';
                if (!in_array($cur['language'], ['zh', 'en'], true)) $cur['language'] = 'zh';
                if (!spx_http_url($cur['base_url']) || !spx_http_url($cur['webhook_url'])) return 'Base URL / webhook must start with http:// or https://';
                $newKey = isset($body['api_key']) && is_string($body['api_key']) ? $body['api_key'] : null;
                if ($newKey !== null && !str_starts_with($newKey, '•')) $cur['api_key'] = trim($newKey);
                elseif ([$cur['provider'], $cur['base_url']] !== $oldTarget) $cur['api_key'] = '';   // never reuse a key for another endpoint
                foreach (['ai_on_alert', 'auto_update'] as $flag) if (array_key_exists($flag, $body)) $cur[$flag] = (bool)$body[$flag];
                if (isset($body['zones']) && is_array($body['zones'])) {
                    foreach ($body['zones'] as $k => $v) {
                        if ($k === 'reference_date' && is_string($v)) $cur['zones'][$k] = substr($v, 0, 10);
                        elseif (array_key_exists($k, SPX_DEFAULT_ZONES) && is_numeric($v) && is_finite((float)$v) && (float)$v > 0) $cur['zones'][$k] = (float)$v;
                    }
                }
                spx_save('settings.json', $cur);
                @unlink(spx_data_dir() . '/cache.json.php');
                return null;
            });
            if ($err) spx_out(400, ['error' => $err]);
            spx_out(200, ['settings' => spx_public_settings()]);
        case 'scan': spx_out(200, spx_scan('manual'));
        case 'ai': spx_out(200, spx_run_ai(spx_snapshot(), spx_load('state.json', [])['events'] ?? []));
        case 'test_webhook':
            if (spx_notify('SPX monitor: webhook test ✅')) spx_out(200, ['ok' => true]);
            spx_out(502, ['error' => 'webhook delivery failed']);
    }
    spx_out(404, ['error' => 'unknown action']);
} catch (Throwable $e) {
    error_log((string)$e);
    spx_out(500, ['error' => $e->getMessage()]);
}
