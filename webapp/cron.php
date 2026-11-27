<?php
// Scheduled scan for PHP hosting. Add to crontab (server clock in any timezone):
//   */5 * * * * php /path/to/webapp/cron.php >/dev/null 2>&1
// It only scans at 10:00–17:00 ET (minute < 5) on US trading days, once per hour.
// Use `php cron.php --force` to scan now.
declare(strict_types=1);
if (PHP_SAPI !== 'cli') { http_response_code(403); exit; }
require __DIR__ . '/api.php';

$now = spx_now();
$force = in_array('--force', $argv, true);
$hour = (int)$now->format('G');
if (!$force && !(spx_is_trading_day($now) && (int)$now->format('i') < 5 && $hour >= 10 && $hour <= 17)) exit(0);

$slot = $now->format('Y-m-d H');
$last = spx_load('cron_slot.json', ['slot' => '']);
if (!$force && ($last['slot'] ?? '') === $slot) exit(0);

$r = spx_scan($force ? 'manual-cli' : ($hour === 17 ? 'scheduled-close' : 'scheduled'));
if (!empty($r['snapshot']['ok'])) spx_save('cron_slot.json', ['slot' => $slot]);   // data failure → retried next run
echo ($r['snapshot']['level'] ?? 'n/a') . ' · new events: ' . count($r['new_events']) . PHP_EOL;
