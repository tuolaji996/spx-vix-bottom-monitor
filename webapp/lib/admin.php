<?php
// Administrator credentials shared by the Python and PHP deployments.
declare(strict_types=1);

const SPX_ADMIN_HASH_ROUNDS = 600000;
const SPX_ADMIN_HASH_PREFIX = 'pbkdf2_sha256$600000$';

function spx_valid_admin_username(string $value): bool {
    return $value !== '' && strlen($value) <= 64 && preg_match('/\A[^:\x00-\x1f\x7f]+\z/u', $value) === 1;
}

function spx_valid_admin_password(string $value): bool {
    return strlen($value) <= 1024 && preg_match('/\A[^\x00-\x1f\x7f]{12,}\z/u', $value) === 1;
}

function spx_admin_password_digest(string $password, string $salt): string {
    return hash_pbkdf2('sha256', $password, $salt, SPX_ADMIN_HASH_ROUNDS, 64);
}

function spx_has_admin_account(array $settings): bool {
    return isset($settings['admin_username'], $settings['admin_password_hash'])
        && is_string($settings['admin_username']) && $settings['admin_username'] !== ''
        && is_string($settings['admin_password_hash']) && $settings['admin_password_hash'] !== '';
}

function spx_admin_config(array $current, array $body, bool $tokenEnabled = false): array {
    $updated = $current;
    $currentUsername = $current['admin_username'] ?? '';
    $username = array_key_exists('admin_username', $body) ? $body['admin_username'] : $currentUsername;
    $password = array_key_exists('admin_password', $body) ? $body['admin_password'] : '';
    $remove = array_key_exists('remove_admin', $body) ? $body['remove_admin'] : false;
    $access = array_key_exists('api_access', $body) ? $body['api_access'] : ($current['api_access'] ?? 'open');

    if (!is_string($username) || !is_string($password) || !is_bool($remove)) {
        throw new InvalidArgumentException('Invalid administrator account fields.');
    }
    $username = trim($username, ' ');
    if ($username !== '' && !spx_valid_admin_username($username)) {
        throw new InvalidArgumentException('Administrator username must be at most 64 UTF-8 bytes, without a colon or control characters.');
    }
    if (!in_array($access, ['open', 'admin'], true)) {
        throw new InvalidArgumentException('Select Open or Administrator only for data API access.');
    }

    if ($remove) {
        if ($password !== '' || !in_array($username, ['', $currentUsername], true)) {
            throw new InvalidArgumentException('Save the new administrator account separately from removing the current account.');
        }
        $updated['admin_username'] = '';
        $updated['admin_password_hash'] = '';
    } elseif ($password !== '') {
        if ($username === '') throw new InvalidArgumentException('Enter an administrator username.');
        if (!spx_valid_admin_password($password)) {
            throw new InvalidArgumentException('Administrator password must have at least 12 characters and at most 1024 UTF-8 bytes, without control characters.');
        }
        $salt = random_bytes(16);
        $updated['admin_username'] = $username;
        $updated['admin_password_hash'] = SPX_ADMIN_HASH_PREFIX . bin2hex($salt) . '$' . spx_admin_password_digest($password, $salt);
    } elseif ($username !== '') {
        if (!spx_has_admin_account($current)) {
            throw new InvalidArgumentException('Enter a password to set up the administrator account.');
        }
        $updated['admin_username'] = $username;
    }
    if ($access === 'admin' && !spx_has_admin_account($updated) && !$tokenEnabled) {
        throw new InvalidArgumentException('Set up an administrator account before restricting data API access.');
    }
    $updated['api_access'] = $access;
    return $updated;
}

function spx_account_matches(array $settings, $username, $password): bool {
    if (!spx_has_admin_account($settings) || !is_string($username) || !is_string($password)
        || !spx_valid_admin_username($username) || !spx_valid_admin_password($password)) return false;
    $stored = $settings['admin_password_hash'];
    $prefix = preg_quote(SPX_ADMIN_HASH_PREFIX, '~');
    if (!is_string($stored) || preg_match('~\A' . $prefix . '([0-9a-f]{32})\$([0-9a-f]{64})\z~D', $stored, $parts) !== 1) {
        return false;
    }
    $passwordMatches = hash_equals($parts[2], spx_admin_password_digest($password, hex2bin($parts[1])));
    $usernameMatches = is_string($settings['admin_username']) && hash_equals($settings['admin_username'], $username);
    return $usernameMatches && $passwordMatches;
}

function spx_basic_credentials($header): ?array {
    if (!is_string($header) || strlen($header) > 2048
        || preg_match('~\ABasic +([A-Za-z0-9+/]+={0,2})\z~iD', $header, $parts) !== 1) return null;
    $decoded = base64_decode($parts[1], true);
    if ($decoded === false || base64_encode($decoded) !== $parts[1]) return null;
    $credentials = explode(':', $decoded, 2);
    if (count($credentials) !== 2 || !spx_valid_admin_username($credentials[0]) || !spx_valid_admin_password($credentials[1])) {
        return null;
    }
    return $credentials;
}
