<?php
// GitHub release checks and opt-in Git updating for PHP deployments.
declare(strict_types=1);

const SPX_REPO = 'tuolaji996/spx-vix-bottom-monitor';
const SPX_RELEASE_ROOT = 'https://github.com/' . SPX_REPO;
const SPX_UPDATE_DEFAULTS = ['auto_check' => true, 'auto_update' => false, 'update_time' => '03:00'];

function spx_update_settings(array $current, array $body): array {
    foreach (['auto_check', 'auto_update'] as $key) {
        if (!array_key_exists($key, $body)) continue;
        if (!is_bool($body[$key])) throw new InvalidArgumentException("$key must be a boolean.");
        $current[$key] = $body[$key];
    }
    if (array_key_exists('update_time', $body)) {
        $clock = $body['update_time'];
        if (!is_string($clock) || !spx_valid_update_clock($clock)) {
            throw new InvalidArgumentException('Update time must use HH:MM Eastern Time.');
        }
        $current['update_time'] = $clock;
    }
    return $current;
}
function spx_valid_update_clock(string $clock): bool {
    return preg_match('/^(?:[01]\d|2[0-3]):[0-5]\d$/D', $clock) === 1;
}
function spx_version(): string {
    $path = dirname(__DIR__) . '/VERSION';
    clearstatcache(true, $path);
    $text = @file_get_contents($path);
    return $text === false ? '0.0.0' : trim($text);
}
function spx_vtuple(string $v): array {
    return preg_match('/^v?(\d+)\.(\d+)\.(\d+)$/D', $v, $m)
        ? [(int)$m[1], (int)$m[2], (int)$m[3]] : [0, 0, 0];
}
function spx_update_mutex(string $name, callable $work) {
    $handle = fopen(spx_data_dir() . "/update-$name.lock.php", 'c');
    if ($handle === false) throw new RuntimeException('Cannot lock the update operation.');
    try {
        if (!flock($handle, LOCK_EX)) throw new RuntimeException('Cannot lock the update operation.');
        return $work();
    } finally {
        flock($handle, LOCK_UN);
        fclose($handle);
    }
}
function spx_update_git(array $args, int $timeout = 15): string {
    $root = dirname(__DIR__, 2);
    $pipes = [];
    $prompt = getenv('GIT_TERMINAL_PROMPT');
    putenv('GIT_TERMINAL_PROMPT=0');
    try {
        $proc = proc_open(array_merge(['git', '-C', $root], $args), [['pipe', 'r'], ['pipe', 'w'], ['pipe', 'w']],
            $pipes, null, null, ['bypass_shell' => true]);
    } finally {
        putenv($prompt === false ? 'GIT_TERMINAL_PROMPT' : 'GIT_TERMINAL_PROMPT=' . $prompt);
    }
    if (!is_resource($proc)) throw new RuntimeException('Cannot start Git.');
    fclose($pipes[0]);
    stream_set_blocking($pipes[1], false);
    stream_set_blocking($pipes[2], false);
    $out = '';
    $deadline = microtime(true) + $timeout;
    try {
        do {
            $out .= stream_get_contents($pipes[1]);
            stream_get_contents($pipes[2]);
            $status = proc_get_status($proc);
            if (!$status['running']) break;
            if (microtime(true) >= $deadline) {
                proc_terminate($proc, 9);
                throw new RuntimeException('Git update timed out.');
            }
            usleep(20000);
        } while (true);
        $out .= stream_get_contents($pipes[1]);
        if ($status['exitcode'] !== 0) throw new RuntimeException('Git refused the update operation.');
        return trim($out);
    } finally {
        fclose($pipes[1]);
        fclose($pipes[2]);
        proc_close($proc);
    }
}
function spx_update_tracking_ref(): ?string {
    $root = dirname(__DIR__, 2);
    if (!defined('SPX_PHP_GIT_UPDATES') || SPX_PHP_GIT_UPDATES !== true || !function_exists('proc_open')
        || !file_exists($root . '/.git') || !is_writable(dirname(__DIR__))) return null;
    try {
        $branch = spx_update_git(['symbolic-ref', '--quiet', '--short', 'HEAD']);
        $remote = spx_update_git(['config', '--get', "branch.$branch.remote"]);
        $ref = spx_update_git(['config', '--get', "branch.$branch.merge"]);
        $url = preg_replace('/\.git$/D', '', strtolower(spx_update_git(['remote', 'get-url', '--', $remote])));
        if (!in_array($url, [strtolower(SPX_RELEASE_ROOT), 'git@github.com:' . SPX_REPO,
            'ssh://git@github.com/' . SPX_REPO], true) || !str_starts_with($ref, 'refs/heads/')) return null;
        spx_update_git(['check-ref-format', $ref]);
        return $ref;
    } catch (Throwable $e) {
        return null;
    }
}
function spx_release_lookup(): array {
    $body = spx_http_get('https://api.github.com/repos/' . SPX_REPO . '/releases/latest', 15);
    $release = json_decode($body, true);
    $tag = $release['tag_name'] ?? null;
    if (!is_string($tag) || !preg_match('/^v?\d+\.\d+\.\d+$/D', $tag)) {
        throw new RuntimeException('GitHub did not return a stable release tag.');
    }
    $notes = (string)($release['body'] ?? '');
    return ['tag' => $tag, 'name' => ($release['name'] ?? '') ?: $tag,
        'url' => SPX_RELEASE_ROOT . '/releases/tag/' . $tag, 'published_at' => $release['published_at'] ?? null,
        'notes' => function_exists('mb_substr') ? mb_substr($notes, 0, 3000) : substr($notes, 0, 3000)];
}
function spx_check_update(bool $force = false, bool $autoCheck = true): array {
    $info = spx_update_mutex('check', function () use ($force, $autoCheck) {
        $cache = spx_load('update_cache.json', []);
        $info = $cache['info'] ?? [];
        $ttl = $force ? 60 : 6 * 3600;
        if (($autoCheck || $force) && time() - ($cache['at'] ?? 0) >= $ttl) {
            try {
                $info = ['latest' => spx_release_lookup(), 'error' => null];
            } catch (Throwable $e) {
                $info['error'] = 'GitHub release check failed. Try again later.';
            }
            $info['checked_at'] = spx_now()->format(DATE_ATOM);
            spx_save('update_cache.json', ['at' => time(), 'info' => $info]);
        }
        return $info;
    });
    $current = spx_version();
    $latest = $info['latest'] ?? null;
    $tag = $latest['tag'] ?? '';
    return $info + ['current' => $current, 'kind' => 'php', 'repo' => SPX_RELEASE_ROOT,
        'available' => is_string($tag) && spx_vtuple($tag) > spx_vtuple($current),
        'can_apply' => spx_update_tracking_ref() !== null, 'auto_check' => $autoCheck];
}
function spx_protected_update_path(string $path): bool {
    return preg_match('#^(?:data|\.venv|\.git|webapp/data|webapp/vendor)(?:/|$)#D', $path) === 1
        || $path === 'webapp/config.php';
}
function spx_apply_update(): array {
    return spx_update_mutex('apply', function () {
        $info = spx_check_update(true);
        if (!empty($info['error']) || empty($info['latest'])) {
            throw new RuntimeException($info['error'] ?? 'No GitHub release found.');
        }
        $old = $info['current'];
        if (!$info['available']) return ['updated' => false, 'current' => $old, 'message' => 'already up to date'];
        $ref = spx_update_tracking_ref();
        if ($ref === null) throw new RuntimeException('This PHP installation requires a manual update.');
        if (spx_update_git(['status', '--porcelain', '--untracked-files=no']) !== '') {
            throw new RuntimeException('The installation has local tracked changes. Save them before updating.');
        }
        $tag = $info['latest']['tag'];
        if (!preg_match('/^v?\d+\.\d+\.\d+$/D', $tag)) throw new RuntimeException('Invalid release tag.');
        $before = spx_update_git(['rev-parse', 'HEAD']);
        $fetch = ['fetch', '--quiet', '--no-tags', '--no-recurse-submodules', '--', SPX_RELEASE_ROOT . '.git'];
        spx_update_git([...$fetch, $ref], 90);
        $branch = spx_update_git(['rev-parse', 'FETCH_HEAD^{commit}']);
        spx_update_git([...$fetch, 'refs/tags/' . $tag], 90);
        $release = spx_update_git(['rev-parse', 'FETCH_HEAD^{commit}']);
        spx_update_git(['merge-base', '--is-ancestor', $release, $branch]);
        if ($before === $release) return ['updated' => false, 'current' => $old, 'message' => 'the released commit is already present'];
        if (spx_vtuple(spx_update_git(['show', $release . ':webapp/VERSION'])) !== spx_vtuple($tag)) {
            throw new RuntimeException('The released checkout has an unexpected version.');
        }
        $changes = explode("\0", spx_update_git(['diff', '--name-only', '-z', $before, $release, '--']));
        foreach ($changes as $path) {
            if (spx_protected_update_path($path)) throw new RuntimeException('The update would overwrite local data or configuration.');
        }
        spx_update_git(['merge', '--quiet', '--ff-only', '--', $release]);
        if (spx_update_git(['rev-parse', 'HEAD']) === $before) {
            return ['updated' => false, 'current' => $old, 'message' => 'the released commit is already present'];
        }
        if (function_exists('opcache_invalidate')) {
            $root = dirname(__DIR__, 2);
            foreach ($changes as $path) if (str_ends_with($path, '.php')) @opcache_invalidate($root . '/' . $path, true);
        }
        return ['updated' => true, 'from' => $old, 'to' => spx_version(), 'warning' => ''];
    });
}
function spx_update_due(DateTimeImmutable $now, array $settings, ?string $lastDay): bool {
    $clock = $settings['update_time'] ?? SPX_UPDATE_DEFAULTS['update_time'];
    return !empty($settings['auto_update']) && is_string($clock) && spx_valid_update_clock($clock)
        && $now->format('H:i') >= $clock && $lastDay !== $now->format('Y-m-d');
}
function spx_run_scheduled_update(DateTimeImmutable $now, array $settings): ?array {
    if (($settings['auto_check'] ?? true) === true) spx_check_update();
    if (!spx_update_due($now, $settings, null) || spx_update_tracking_ref() === null) return null;
    $due = spx_update_mutex('schedule', function () use ($now, $settings) {
        $last = spx_load('update_schedule.json', []);
        if (!spx_update_due($now, $settings, $last['day'] ?? null)) return false;
        spx_save('update_schedule.json', ['day' => $now->format('Y-m-d')]);
        return true;
    });
    if (!$due) return null;
    $info = spx_check_update(true);
    return !empty($info['available']) && empty($info['error']) ? spx_apply_update() : null;
}
