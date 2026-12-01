<?php
// Customer-authorized Schwab market data. No accounts or trading endpoints.
declare(strict_types=1);

const SPX_SCHWAB_ORIGIN = 'https://api.schwabapi.com';
const SPX_SCHWAB_SOURCE = 'Charles Schwab';
const SPX_SCHWAB_DEFAULT_SYMBOLS = ['spx'=>'$SPX', 'vix'=>'$VIX', 'vix3m'=>'', 'vvix'=>'', 'dxy'=>''];
const SPX_SCHWAB_MAX_RESPONSE = 4 * 1024 * 1024;

function spx_schwab_json(string $path, array $headers, ?string $body = null): array {
    if (!function_exists('curl_init')) throw new RuntimeException('PHP cURL is required to connect to Schwab');
    $handle = curl_init(SPX_SCHWAB_ORIGIN . $path);
    $response = '';
    curl_setopt_array($handle, [
        CURLOPT_HTTPHEADER => array_merge(['Accept: application/json'], $headers),
        CURLOPT_FOLLOWLOCATION => false,
        CURLOPT_TIMEOUT => 12,
        CURLOPT_WRITEFUNCTION => static function ($handle, string $data) use (&$response): int {
            if (strlen($response) + strlen($data) > SPX_SCHWAB_MAX_RESPONSE) return 0;
            $response .= $data;
            return strlen($data);
        },
    ]);
    if ($body !== null) {
        curl_setopt_array($handle, [CURLOPT_POST => true, CURLOPT_POSTFIELDS => $body]);
    }
    $ok = curl_exec($handle);
    $status = curl_getinfo($handle, CURLINFO_RESPONSE_CODE);
    unset($handle);
    if ($status >= 300) throw new RuntimeException("Schwab request failed (HTTP $status)");
    $decoded = $ok ? json_decode($response, true) : null;
    if (!is_array($decoded)) throw new RuntimeException('Schwab did not return a usable response');
    return $decoded;
}

function spx_schwab_redirect_parts($uri): array {
    if (!is_string($uri) || !preg_match('/^[!-~]{1,255}$/D', $uri)) {
        throw new InvalidArgumentException('Enter the exact HTTPS callback URL registered with Schwab');
    }
    $parsed = parse_url($uri);
    if (!$parsed || ($parsed['scheme'] ?? '') !== 'https' || empty($parsed['host'])
        || isset($parsed['user']) || isset($parsed['pass']) || ($parsed['port'] ?? null) === 0
        || strpbrk($uri, "?#\\") !== false) {
        throw new InvalidArgumentException('Use a registered HTTPS callback URL without credentials, query or fragment');
    }
    return $parsed;
}

function spx_schwab_normalize_symbols($symbols = null): array {
    if ($symbols === null) return SPX_SCHWAB_DEFAULT_SYMBOLS;
    if (!is_array($symbols) || array_diff_key($symbols, SPX_SCHWAB_DEFAULT_SYMBOLS)) {
        throw new InvalidArgumentException('Invalid Schwab symbol mapping');
    }
    $result = SPX_SCHWAB_DEFAULT_SYMBOLS;
    foreach ($symbols as $key => $symbol) {
        if (!is_string($symbol) || !preg_match('~^[A-Z0-9.$/_-]{0,32}$~D', strtoupper(trim($symbol)))) {
            throw new InvalidArgumentException('Enter a valid Schwab symbol, or leave it blank');
        }
        $result[$key] = strtoupper(trim($symbol));
    }
    return $result;
}

function spx_schwab_validate_configuration($clientId, $clientSecret, $redirectUri, $symbols = null): array {
    if (!is_string($clientId) || !preg_match('/^[a-zA-Z0-9_-]{1,128}$/D', $clientId)) {
        throw new InvalidArgumentException('Enter your Schwab app key');
    }
    if (!is_string($clientSecret) || !preg_match('/^[ -~]{1,256}$/D', $clientSecret)) {
        throw new InvalidArgumentException('Enter your Schwab app secret');
    }
    spx_schwab_redirect_parts($redirectUri);
    return spx_schwab_normalize_symbols($symbols);
}

function spx_schwab_begin_auth($clientId, $redirectUri, ?int $now = null): array {
    spx_schwab_validate_configuration($clientId, 'unused', $redirectUri);
    $state = rtrim(strtr(base64_encode(random_bytes(32)), '+/', '-_'), '=');
    $query = http_build_query(['response_type'=>'code', 'client_id'=>$clientId, 'redirect_uri'=>$redirectUri, 'state'=>$state],
        '', '&', PHP_QUERY_RFC3986);
    return ['authorization_url'=>SPX_SCHWAB_ORIGIN . '/v1/oauth/authorize?' . $query, 'state'=>$state,
        'expires_at'=>($now ?? time()) + 600, 'client_id'=>$clientId, 'redirect_uri'=>$redirectUri];
}

function spx_schwab_callback_code(string $clientId, string $redirectUri, $pending, $callbackUrl, int $now): string {
    $expected = spx_schwab_redirect_parts($redirectUri);
    if (!is_array($pending) || ($pending['client_id'] ?? null) !== $clientId
        || ($pending['redirect_uri'] ?? null) !== $redirectUri || !is_int($pending['expires_at'] ?? null)
        || $pending['expires_at'] <= $now || !is_string($pending['state'] ?? null)) {
        throw new InvalidArgumentException('Start a new Schwab login');
    }
    if (!is_string($callbackUrl) || !preg_match('/^[!-~]{1,4096}$/D', $callbackUrl) || strpbrk($callbackUrl, "#\\") !== false) {
        throw new InvalidArgumentException('Paste the full callback URL from the Schwab login');
    }
    $callback = parse_url($callbackUrl);
    if (!$callback || ($callback['scheme'] ?? null) !== $expected['scheme'] || ($callback['host'] ?? null) !== $expected['host']
        || ($callback['port'] ?? null) !== ($expected['port'] ?? null) || ($callback['path'] ?? '/') !== ($expected['path'] ?? '/')
        || isset($callback['user']) || isset($callback['pass'])) {
        throw new InvalidArgumentException('The pasted URL does not match the registered callback');
    }
    $values = [];
    $fields = explode('&', $callback['query'] ?? '');
    if (count($fields) > 12) throw new InvalidArgumentException('Paste the full callback URL from the Schwab login');
    foreach ($fields as $field) {
        if ($field === '') continue;
        [$key, $value] = array_pad(explode('=', $field, 2), 2, '');
        $key = urldecode($key);
        if (array_key_exists($key, $values)) throw new InvalidArgumentException('The callback did not match this Schwab login');
        $values[$key] = urldecode($value);
    }
    if (!hash_equals($pending['state'], $values['state'] ?? '')) {
        throw new InvalidArgumentException('The callback did not match this Schwab login');
    }
    $code = $values['code'] ?? '';
    if (array_key_exists('error', $values) || !preg_match('/^[ -~]{1,2048}$/D', $code)) {
        throw new InvalidArgumentException('Schwab did not authorize this login');
    }
    return $code;
}

function spx_schwab_tokens(string $clientId, string $clientSecret, array $fields, int $now, string $refresh = ''): array {
    $response = spx_schwab_json('/v1/oauth/token', [
        'Authorization: Basic ' . base64_encode("$clientId:$clientSecret"),
        'Content-Type: application/x-www-form-urlencoded',
    ], http_build_query($fields, '', '&', PHP_QUERY_RFC3986));
    $access = $response['access_token'] ?? '';
    $refresh = ($response['refresh_token'] ?? '') ?: $refresh;
    $lifetime = $response['expires_in'] ?? null;
    if (!is_string($access) || !preg_match('/^[ -~]+$/D', $access) || !is_string($refresh) || $refresh === ''
        || !is_int($lifetime) || $lifetime <= 0) {
        throw new RuntimeException('Schwab did not return usable access credentials');
    }
    return ['access_token'=>$access, 'refresh_token'=>$refresh, 'expires_at'=>$now + $lifetime];
}

function spx_schwab_exchange_callback($clientId, $clientSecret, $redirectUri, $pending, $callbackUrl, ?int $now = null): array {
    spx_schwab_validate_configuration($clientId, $clientSecret, $redirectUri);
    $now ??= time();
    $code = spx_schwab_callback_code($clientId, $redirectUri, $pending, $callbackUrl, $now);
    return spx_schwab_tokens($clientId, $clientSecret,
        ['grant_type'=>'authorization_code', 'code'=>$code, 'redirect_uri'=>$redirectUri], $now);
}

function spx_schwab_refresh_tokens(string $clientId, string $clientSecret, $tokens, ?int $now = null): array {
    $refresh = is_array($tokens) ? ($tokens['refresh_token'] ?? '') : '';
    if (!is_string($refresh) || $refresh === '') throw new RuntimeException('Connect to Schwab to sync data');
    return spx_schwab_tokens($clientId, $clientSecret, ['grant_type'=>'refresh_token', 'refresh_token'=>$refresh], $now ?? time(), $refresh);
}

function spx_schwab_number($value): bool {
    return (is_int($value) || is_float($value)) && is_finite($value);
}

function spx_schwab_market_time($value, DateTimeImmutable $now): ?DateTimeImmutable {
    if (!spx_schwab_number($value) || $value <= 0 || $value > (float)$now->format('U.u') * 1000) return null;
    return (new DateTimeImmutable('@' . intdiv((int)$value, 1000)))->setTimezone(new DateTimeZone('America/New_York'));
}

function spx_schwab_candles(array $payload, DateTimeImmutable $now): array {
    $bars = [];
    foreach ($payload['candles'] ?? [] as $candle) {
        if (!is_array($candle)) continue;
        $at = spx_schwab_market_time($candle['datetime'] ?? null, $now);
        $open = $candle['open'] ?? null; $high = $candle['high'] ?? null;
        $low = $candle['low'] ?? null; $close = $candle['close'] ?? null;
        if (!$at || !spx_schwab_number($open) || !spx_schwab_number($high) || !spx_schwab_number($low) || !spx_schwab_number($close)
            || $low > min($open, $close) || $high < max($open, $close)) continue;
        $date = $at->format('Y-m-d');
        $bars[$date] = ['date'=>$date, 'open'=>$open, 'high'=>$high, 'low'=>$low, 'close'=>$close];
    }
    if (!$bars) throw new RuntimeException('Schwab did not return daily candles for this symbol');
    ksort($bars);
    return array_values($bars);
}

function spx_schwab_fetch_series(string $symbol, string $accessToken, ?DateTimeImmutable $now = null): array {
    if (!preg_match('~^[A-Z0-9.$/_-]{1,32}$~D', $symbol)) throw new InvalidArgumentException('Enter a valid Schwab symbol');
    if (!preg_match('/^[ -~]+$/D', $accessToken)) throw new RuntimeException('Connect to Schwab to sync data');
    $now ??= new DateTimeImmutable();
    $headers = ['Authorization: Bearer ' . $accessToken];
    $query = http_build_query(['symbol'=>$symbol, 'periodType'=>'month', 'period'=>6, 'frequencyType'=>'daily',
        'frequency'=>1, 'needExtendedHoursData'=>'false'], '', '&', PHP_QUERY_RFC3986);
    $bars = spx_schwab_candles(spx_schwab_json('/marketdata/v1/pricehistory?' . $query, $headers), $now);
    $price = null; $quoteTime = null;
    try {
        $query = http_build_query(['symbols'=>$symbol, 'fields'=>'quote'], '', '&', PHP_QUERY_RFC3986);
        $quotes = spx_schwab_json('/marketdata/v1/quotes?' . $query, $headers);
        $quote = $quotes[$symbol]['quote'] ?? [];
        $latest = $quote['lastPrice'] ?? null;
        $at = spx_schwab_market_time(($quote['tradeTime'] ?? null) ?: ($quote['quoteTime'] ?? null), $now);
        if ($at && spx_schwab_number($latest)) {
            $price = $latest;
            $quoteTime = $at->format(DateTimeInterface::ATOM);
        }
    } catch (RuntimeException) { /* The raw daily series remains usable without a live quote. */ }
    return ['symbol'=>$symbol, 'bars'=>$bars, 'price'=>$price, 'quote_time'=>$quoteTime,
        'exchange_tz'=>'America/New_York', 'source'=>SPX_SCHWAB_SOURCE];
}
