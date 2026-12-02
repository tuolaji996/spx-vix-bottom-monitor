<?php
// JSON API for the PHP deployment (same actions as webapp/server.py).
//   GET  api.php?action=status|events|settings|ai_log|health
//   POST api.php?action=settings|scan|ai|test_webhook   (needs X-Requested-With + admin token)
// Scheduled scans: add cron.php to crontab (see README).
declare(strict_types=1);
require __DIR__ . '/lib/engine.php';
require __DIR__ . '/lib/ai.php';
require __DIR__ . '/lib/admin.php';
require __DIR__ . '/lib/backup.php';
require __DIR__ . '/lib/schwab.php';
require __DIR__ . '/lib/update.php';
require __DIR__ . '/lib/level_store.php';
@include __DIR__ . '/config.php';   // optional: define('ADMIN_TOKEN', '...'); define('DATA_DIR', '...');

const SPX_CACHE_SECONDS = 60;
const SPX_DEFAULT_HISTORY_RETENTION_DAYS = 180;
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
function spx_valid_history_retention($days): bool {
    return is_int($days) && $days >= 1 && $days <= 365;
}
function spx_settings(): array {
    $s = array_merge(SPX_UPDATE_DEFAULTS, ['provider' => '', 'api_key' => '', 'model' => '', 'base_url' => '', 'language' => 'zh',
        'ai_on_alert' => false, 'webhook_url' => '', 'zones' => SPX_DEFAULT_ZONES, 'market_provider' => 'yahoo',
        'history_retention_days' => SPX_DEFAULT_HISTORY_RETENTION_DAYS,
        'api_access' => 'open', 'admin_username' => '', 'admin_password_hash' => ''],
        defined('SPX_INITIAL_SETTINGS') ? SPX_INITIAL_SETTINGS : [], spx_load('settings.json', []));
    $s['zones'] = array_merge(SPX_DEFAULT_ZONES, $s['zones'] ?? []);
    if (!spx_valid_history_retention($s['history_retention_days'])) $s['history_retention_days'] = SPX_DEFAULT_HISTORY_RETENTION_DAYS;
    return $s;
}
function spx_public_settings(): array {
    $s = spx_settings();
    $s['admin_account'] = spx_has_admin_account($s);
    unset($s['admin_password_hash']);
    $configured = spx_load('schwab.json', []);
    $s['schwab'] = ['client_id' => $configured['client_id'] ?? '', 'redirect_uri' => $configured['redirect_uri'] ?? '',
        'symbols' => $configured['symbols'] ?? SPX_SCHWAB_DEFAULT_SYMBOLS, 'connected' => !empty($configured['tokens'])];
    $s['api_key'] = $s['api_key'] ? str_repeat('•', 8) . substr($s['api_key'], -4) : '';
    $s['webhook_url'] = $s['webhook_url'] ? '(set)' : '';
    return $s;
}
function spx_history_cutoff(int $days, DateTimeImmutable $now): string {
    return $now->modify('-' . ($days - 1) . ' days')->format('Y-m-d');
}
function spx_history_time($value): ?DateTimeImmutable {
    if (!is_string($value)) return null;
    $at = DateTimeImmutable::createFromFormat(DateTimeInterface::ATOM, $value);
    return $at === false ? null : $at->setTimezone(spx_tz());
}
function spx_collect_level_rows(array $records, string $cutoff, string $today): array {
    $byDate = [];
    foreach ($records as $row) {
        $date = $row['date'] ?? null;
        $at = spx_history_time($row['at'] ?? null);
        if (!$at || $at->format('Y-m-d') !== $date || $date < $cutoff || $date > $today) continue;
        if (!isset($byDate[$date]) || $at > spx_history_time($byDate[$date]['at'])) $byDate[$date] = $row;
    }
    krsort($byDate);
    return array_values($byDate);
}
function spx_level_history(array $state, int $days, DateTimeImmutable $now): array {
    $today = $now->format('Y-m-d');
    $cutoff = spx_history_cutoff($days, $now);
    $result = ['retention_days' => $days, 'cutoff' => $cutoff, 'observations' => []];
    try {
        $config = spx_level_storage_config();
        $result['storage'] = $config['backend'];
        $records = (array)($state['level_history'] ?? []);
        if ($config['backend'] !== 'json') {
            $records = array_merge(spx_read_level_database($config, $cutoff, $today), $records);
        }
        $result['observations'] = spx_collect_level_rows($records, $cutoff, $today);
    } catch (Throwable $e) {
        error_log('Level history read failed (' . get_class($e) . ')');
        $result['error'] = 'unavailable';
    }
    return $result;
}
function spx_retain_level_history(array &$state, int $days, DateTimeImmutable $now, ?array $observation = null): bool {
    $cutoff = spx_history_cutoff($days, $now);
    $records = (array)($state['level_history'] ?? []);
    if ($observation !== null) $records[] = $observation;
    $records = spx_collect_level_rows($records, $cutoff, $now->format('Y-m-d'));
    try {
        $config = spx_level_storage_config();
        if ($config['backend'] === 'json') {
            $state['level_history'] = $records;
        } else {
            spx_retain_level_database($config, $cutoff, $records);
            unset($state['level_history']);
        }
        return true;
    } catch (Throwable $e) {
        error_log('Level history write failed (' . get_class($e) . ')');
        return false;
    }
}
function spx_quote_sources(array $snap): string {
    $providers = array_values(array_unique(array_filter(array_column(array_filter($snap['quotes'] ?? []), 'source'))));
    sort($providers);
    return $providers ? implode(' + ', $providers) : 'Yahoo Finance';
}
function spx_level_observation(array $snap, DateTimeImmutable $now): ?array {
    $level = $snap['level'] ?? null; $action = $snap['action'] ?? null;
    if (empty($snap['ok']) || !in_array($level, [1, 2, 3], true) || !in_array($action, ['add', 'wait', 'suspend'], true)) return null;
    $at = spx_history_time($snap['generated_at'] ?? null);
    $date = $now->format('Y-m-d');
    $ts = $snap['term_structure'];
    if (!$at || $at > $now || $at->format('Y-m-d') !== $date || !spx_is_trading_day($now) || $ts['r_date'] !== $date) return null;
    foreach (['spx', 'vix', 'vix3m', 'vvix'] as $symbol) {
        $quote = $snap['quotes'][$symbol] ?? [];
        $quoteAt = spx_history_time($quote['quote_time'] ?? null);
        if (!$quoteAt || $quoteAt->format('Y-m-d') !== $date || $quoteAt > $at || ($quote['last_bar_date'] ?? null) !== $date) return null;
    }
    $row = ['date' => $date, 'at' => $snap['generated_at'], 'level' => $level, 'action' => $action,
        'zone' => $snap['spx']['zone'], 'r' => $ts['r'], 'provider' => spx_quote_sources($snap)];
    foreach (['positive', 'negative'] as $key) {
        $row[$key] = [];
        foreach ($snap['signals'][$key] as $signal) {
            if ($signal['on']) $row[$key][] = array_intersect_key($signal, array_flip(['key', 'zh', 'en']));
        }
    }
    return $row;
}
function spx_market_data(bool $force = false): array {
    $provider = spx_settings()['market_provider'];
    $configured = $provider === 'schwab' ? spx_load('schwab.json', []) : [];
    $key = [$provider, $configured['generation'] ?? null];
    $cache = spx_load('market_cache.json', null);
    if (!$force && $cache && $cache['key'] === $key && time() - $cache['at'] < SPX_CACHE_SECONDS) return $cache['result'];
    if ($provider === 'schwab') {
        $configured = spx_with_lock(function () {
            $app = spx_load('schwab.json', []);
            if (!empty($app['tokens']) && $app['tokens']['expires_at'] <= time() + 60) {
                try {
                    $app['tokens'] = spx_schwab_refresh_tokens($app['client_id'], $app['client_secret'], $app['tokens']);
                    spx_save('schwab.json', $app);
                } catch (Throwable $error) {
                    $app['tokens'] = [];
                }
            }
            return $app;
        });
        $data = []; $errors = [];
        $accessToken = $configured['tokens']['access_token'] ?? '';
        if ($accessToken === '') $errors[] = 'Charles Schwab: sign in again to sync; using Yahoo Finance where available.';
        foreach (SPX_SYMBOLS as $series => $yahooSymbol) {
            $symbol = $configured['symbols'][$series] ?? '';
            if ($accessToken !== '' && $symbol !== '') {
                try {
                    $result = spx_schwab_fetch_series($symbol, $accessToken);
                    if ($result['bars']) { $data[$series] = $result; continue; }
                } catch (Throwable $error) {}
                $errors[] = "$series: Schwab history unavailable; trying Yahoo Finance.";
            }
            try {
                $data[$series] = spx_fetch_series($yahooSymbol);
                $data[$series]['source'] = 'Yahoo Finance (fallback)';
            } catch (Throwable $error) {
                $data[$series] = null;
                $errors[] = "$series: Yahoo Finance fallback unavailable.";
            }
        }
    } else {
        [$data, $errors] = spx_fetch_all();
    }
    $result = [$data, $errors];
    spx_with_lock(fn() => spx_save('market_cache.json', ['at' => time(), 'key' => $key, 'result' => $result]));
    return $result;
}
function spx_snapshot(bool $force = false): array {
    $c = spx_load('cache.json', null);
    if (!$force && $c && time() - ($c['at'] ?? 0) < SPX_CACHE_SECONDS) return $c['snap'];
    [$data, $errors] = spx_market_data($force);
    $zones = spx_settings()['zones'];
    $now = spx_now();
    $snap = spx_evaluate($data, $errors, $zones, $now);
    $snap['chart'] = spx_build_chart($data, $zones, $now);
    spx_with_lock(fn() => spx_save('cache.json', ['at' => time(), 'snap' => $snap]));
    return $snap;
}
function spx_data_export(array $query, bool $download): array {
    $now = spx_now();
    $options = spx_backup_options($query, $now);
    $needsLevels = in_array($options['kind'], ['levels', 'both'], true);
    [$raw, $errors] = spx_market_data();
    $current = spx_settings();
    $chart = $needsLevels ? spx_build_chart($raw, $current['zones'], $now) : [];
    $history = $needsLevels ? spx_level_history((array)spx_load('state.json', []), $current['history_retention_days'], $now) : [];
    if (isset($history['error'])) $errors[] = 'Recorded history unavailable';
    $observations = $history['observations'] ?? [];
    if ($download) return spx_build_backup($options, $raw, $chart, $observations, $errors);
    $data = []; $provider = $chart['source'] ?? 'Yahoo Finance';
    if (in_array($options['kind'], ['raw','both'], true)) $data['raw'] = spx_backup_raw_rows($raw, $options, $provider);
    if ($needsLevels) $data['levels'] = spx_backup_level_rows($chart, $observations, $options, $provider);
    return ['range' => ['start' => $options['start'], 'end' => $options['end'], 'timezone' => 'America/New_York'],
        'data' => $data, 'issue_count' => count($errors)];
}
function spx_schwab_login(string $action, array $body): array {
    return spx_with_lock(function () use ($action, $body) {
        if ($action === 'schwab_begin') {
            $clientId = $body['client_id'] ?? null;
            $saved = spx_load('schwab.json', []);
            $clientSecret = ($body['client_secret'] ?? '') ?: ($clientId === ($saved['client_id'] ?? null) ? ($saved['client_secret'] ?? null) : null);
            $redirectUri = $body['redirect_uri'] ?? null;
            $symbols = spx_schwab_validate_configuration($clientId, $clientSecret, $redirectUri, $body['symbols'] ?? null);
            $pending = spx_schwab_begin_auth($clientId, $redirectUri);
            spx_save('schwab-pending.json', ['pending' => $pending, 'client_id' => $clientId, 'client_secret' => $clientSecret,
                'redirect_uri' => $redirectUri, 'symbols' => $symbols]);
            return ['authorization_url' => $pending['authorization_url']];
        }
        $current = spx_settings();
        if ($action === 'schwab_complete') {
            $config = spx_load('schwab-pending.json', []);
            if (!$config) throw new InvalidArgumentException('Start Schwab sign-in first');
            $pending = $config['pending'];
            unset($config['pending']);
            $config['tokens'] = spx_schwab_exchange_callback($config['client_id'], $config['client_secret'], $config['redirect_uri'],
                $pending, $body['callback_url'] ?? null);
            $config['generation'] = $pending['state'];
            spx_save('schwab.json', $config);
            $current['market_provider'] = 'schwab';
        } else {
            spx_save('schwab.json', []);
            $current['market_provider'] = 'yahoo';
        }
        spx_save('schwab-pending.json', []);
        spx_save('settings.json', $current);
        @unlink(spx_data_dir() . '/cache.json.php');
        @unlink(spx_data_dir() . '/market_cache.json.php');
        return ['settings' => spx_public_settings()];
    });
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
    $lines[] = "{$s['confirmation']} · {$s['generated_at']} ET · " . spx_quote_sources($s);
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
    [$new, $state, $toSend, $historySaved] = spx_with_lock(function () use ($snap, $reason) {
        $state = spx_load('state.json', []);
        if (!is_array($state)) $state = [];
        $state += ['last' => null, 'sent' => [], 'events' => [], 'pending' => []];
        $new = array_values(array_filter(spx_detect_events($state['last'], $snap), fn($e) => !in_array($e['key'], $state['sent'], true)));
        if (!empty($snap['ok'])) $state['last'] = array_intersect_key($snap, array_flip(['ok', 'level', 'action', 'term_structure', 'generated_at', 'confirmation']));
        foreach ($new as &$e) { $e['level'] = $snap['level'] ?? null; $e['reason'] = $reason; } unset($e);
        $state['sent'] = array_slice(array_merge($state['sent'], array_column($new, 'key')), -500);
        $state['events'] = array_slice(array_merge($state['events'], $new), -200);
        $state['last_scan'] = ['at' => $snap['generated_at'], 'reason' => $reason, 'new_events' => count($new)];
        $now = spx_now();
        $historySaved = spx_retain_level_history($state, spx_settings()['history_retention_days'], $now, spx_level_observation($snap, $now));
        $toSend = array_slice(array_merge($state['pending'], $new), -50);   // undelivered alerts retry next scan
        spx_save('state.json', $state);
        return [$new, $state, $toSend, $historySaved];
    });
    $result = ['snapshot' => $snap, 'new_events' => $new];
    if (!$historySaved) $result['level_history_error'] = 'unavailable';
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
            $st = spx_load('state.json', []);
            $st['pending'] = $delivered ? [] : $toSend;
            spx_save('state.json', $st);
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

function spx_authorized_admin(array $settings, string $token, bool $local, bool $credentialOnly = false): bool {
    if ($token !== '' && hash_equals($token, (string)($_SERVER['HTTP_X_ADMIN_TOKEN'] ?? ''))) return true;
    if (spx_has_admin_account($settings)) {
        $basic = isset($_SERVER['PHP_AUTH_USER'], $_SERVER['PHP_AUTH_PW'])
            ? [$_SERVER['PHP_AUTH_USER'], $_SERVER['PHP_AUTH_PW']]
            : spx_basic_credentials($_SERVER['HTTP_AUTHORIZATION'] ?? $_SERVER['REDIRECT_HTTP_AUTHORIZATION'] ?? null);
        return $basic !== null && spx_account_matches($settings, $basic[0], $basic[1]);
    }
    return $token === '' && $local && !$credentialOnly;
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
    $current = spx_settings();
    if ($_SERVER['REQUEST_METHOD'] === 'GET') {
        if ($current['api_access'] === 'admin' && in_array($action, ['status', 'events', 'ai_log', 'data'], true)
            && !spx_authorized_admin($current, $adminToken, $local, true)) {
            if ($action === 'data') header('WWW-Authenticate: Basic realm="SPX Monitor", charset="UTF-8"');
            spx_out(401, ['error' => 'administrator sign-in required']);
        }
        if ($action === 'settings' && ($adminToken !== '' || spx_has_admin_account($current))
            && !spx_authorized_admin($current, $adminToken, $local, true)) {
            spx_out(401, ['error' => 'administrator sign-in required']);
        }
        if (in_array($action, ['auth', 'backup'], true) && !spx_authorized_admin($current, $adminToken, $local)) {
            spx_out(401, ['error' => 'administrator sign-in required']);
        }
        switch ($action) {
            case 'auth': spx_out(200, ['authorized' => true]);
            case 'data':
            case 'backup':
                try { $export = spx_data_export($_GET, $action === 'backup'); }
                catch (InvalidArgumentException $e) { spx_out(400, ['error' => $e->getMessage()]); }
                if ($action === 'data') spx_out(200, $export);
                [$filename, $mime, $bytes] = $export;
                header('Content-Type: ' . $mime);
                header('Content-Disposition: attachment; filename="' . $filename . '"');
                header('Cache-Control: no-store');
                header('X-Content-Type-Options: nosniff');
                echo $bytes;
                exit;
            case 'status':
                $snap = spx_snapshot();
                $st = (array)spx_load('state.json', []);
                spx_out(200, ['snapshot' => $snap, 'last_scan' => $st['last_scan'] ?? null, 'backend' => 'php', 'version' => spx_version(),
                    'admin_required' => $adminToken !== '' || spx_has_admin_account($current) || !$local, 'pending_alerts' => count($st['pending'] ?? []),
                    'level_history' => spx_level_history($st, spx_settings()['history_retention_days'], spx_now())]);
            case 'events': spx_out(200, ['events' => array_reverse(spx_load('state.json', [])['events'] ?? [])]);
            case 'settings': spx_out(200, ['settings' => spx_public_settings(), 'default_models' => SPX_DEFAULT_MODELS]);
            case 'ai_log': spx_out(200, ['log' => array_reverse(spx_load('ai_log.json', []))]);
            case 'health': spx_out(200, ['ok' => true, 'version' => spx_version()]);
            case 'version': spx_out(200, spx_check_update(($_GET['refresh'] ?? '') === '1', $current['auto_check']));
        }
        spx_out(404, ['error' => 'unknown action']);
    }
    if ($_SERVER['REQUEST_METHOD'] !== 'POST') spx_out(405, ['error' => 'method not allowed']);
    if (($_SERVER['HTTP_X_REQUESTED_WITH'] ?? '') !== 'spx-monitor') spx_out(401, ['error' => 'missing X-Requested-With header']);
    if (!spx_authorized_admin($current, $adminToken, $local)) {
        $message = $adminToken !== '' || spx_has_admin_account($current) ? 'administrator sign-in required'
            : 'Set ADMIN_TOKEN in webapp/config.php to enable administrator setup on a public server.';
        spx_out(401, ['error' => $message]);
    }
    $raw = file_get_contents('php://input');
    if (strlen((string)$raw) > 1000000) spx_out(413, ['error' => 'too large']);
    $body = json_decode($raw ?: '{}', true);
    if (!is_array($body)) spx_out(400, ['error' => 'bad json']);

    switch ($action) {
        case 'settings':
            $err = spx_with_lock(function () use ($body, $adminToken) {
                $previous = spx_settings();
                try { $cur = spx_update_settings(spx_admin_config($previous, $body, $adminToken !== ''), $body); }
                catch (InvalidArgumentException $e) { return $e->getMessage(); }
                if (array_key_exists('market_provider', $body)) {
                    $provider = $body['market_provider'];
                    if (!in_array($provider, ['yahoo','schwab'], true) || ($provider === 'schwab' && empty(spx_load('schwab.json', [])['tokens']))) {
                        return 'Connect Schwab before selecting it as the source.';
                    }
                    $cur['market_provider'] = $provider;
                }
                if (array_key_exists('history_retention_days', $body)) {
                    $days = $body['history_retention_days'];
                    if (!spx_valid_history_retention($days)) return 'history_retention_days must be an integer from 1 to 365';
                    $cur['history_retention_days'] = $days;
                }
                $oldTarget = [$cur['provider'], $cur['base_url']];
                foreach (['provider', 'model', 'base_url', 'language', 'webhook_url'] as $k)
                    if (isset($body[$k]) && is_string($body[$k]) && $body[$k] !== '(set)') $cur[$k] = trim($body[$k]);
                if ($cur['provider'] !== '' && !array_key_exists($cur['provider'], SPX_DEFAULT_MODELS)) return 'unknown provider';
                if (!in_array($cur['language'], ['zh', 'en'], true)) $cur['language'] = 'zh';
                if (!spx_http_url($cur['base_url']) || !spx_http_url($cur['webhook_url'])) return 'Base URL / webhook must start with http:// or https://';
                $newKey = isset($body['api_key']) && is_string($body['api_key']) ? $body['api_key'] : null;
                if ($newKey !== null && !str_starts_with($newKey, '•')) $cur['api_key'] = trim($newKey);
                elseif ([$cur['provider'], $cur['base_url']] !== $oldTarget) $cur['api_key'] = '';   // never reuse a key for another endpoint
                if (array_key_exists('ai_on_alert', $body)) $cur['ai_on_alert'] = (bool)$body['ai_on_alert'];
                if (isset($body['zones']) && is_array($body['zones'])) {
                    foreach ($body['zones'] as $k => $v) {
                        if ($k === 'reference_date' && is_string($v)) $cur['zones'][$k] = substr($v, 0, 10);
                        elseif (array_key_exists($k, SPX_DEFAULT_ZONES) && is_numeric($v) && is_finite((float)$v) && (float)$v > 0) $cur['zones'][$k] = (float)$v;
                    }
                }
                spx_save('settings.json', $cur);
                if ($cur['history_retention_days'] !== $previous['history_retention_days']) {
                    $state = (array)spx_load('state.json', []);
                    $before = $state;
                    if (!spx_retain_level_history($state, $cur['history_retention_days'], spx_now())) {
                        spx_save('settings.json', $previous);
                        return ['code' => 503, 'message' => 'Level history storage is unavailable. Settings were kept.'];
                    }
                    if ($state !== $before) spx_save('state.json', $state);
                }
                @unlink(spx_data_dir() . '/cache.json.php');
                return null;
            });
            if ($err) spx_out($err['code'] ?? 400, ['error' => $err['message'] ?? $err]);
            spx_out(200, ['settings' => spx_public_settings()]);
        case 'scan': spx_out(200, spx_scan('manual'));
        case 'update': spx_out(200, spx_apply_update());
        case 'schwab_begin':
        case 'schwab_complete':
        case 'schwab_disconnect':
            try { spx_out(200, spx_schwab_login($action, $body)); }
            catch (InvalidArgumentException $e) { spx_out(400, ['error' => $e->getMessage()]); }
            catch (RuntimeException $e) { spx_out(502, ['error' => $e->getMessage()]); }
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
