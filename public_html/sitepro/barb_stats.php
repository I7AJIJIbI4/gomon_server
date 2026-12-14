<?php
// Оцінка й кількість відгуків Dr. Gomon на Barb.ua — для рядка під Google-відгуками
// на головній сторінці (a188dd94…php). Беремо з банера програми «Амбасадор Barb»: це SVG,
// який Barb сам оновлює («Рейтинг 10», «12 відгуків»). Кеш на добу в /tmp.
// Barb недоступний або змінив формат — показуємо останнє збережене значення;
// якщо ще нічого не збережено — null, і рядок виводиться без цифр.
// Сторінок тут немає: файл лише підключається з головної.

const BARB_BANNER_URL = 'https://barb.ua/p/50603-dark-r-bg.svg';

function barb_parse_banner($svg) {
    if (!is_string($svg)
        || !preg_match('/Рейтинг\s+([0-9]+(?:[.,][0-9]+)?)/u', $svg, $r)
        || !preg_match('/([0-9]+)\s+відгук/u', $svg, $c)) {
        return null;
    }
    return ['rating' => str_replace('.', ',', $r[1]), 'count' => (int)$c[1]];
}

function barb_stats($cache = null, $fetch = null) {
    $cache = $cache ?: sys_get_temp_dir() . '/drgomon_barb_stats.json';
    $saved = is_readable($cache) ? json_decode((string)@file_get_contents($cache), true) : null;
    if (is_array($saved) && time() - (int)@filemtime($cache) < 86400) {
        return !empty($saved['rating']) ? $saved : null;
    }
    if ($fetch === null) {
        $fetch = function () {
            $ctx = stream_context_create(['http' => [
                'timeout' => 3, 'user_agent' => 'Mozilla/5.0 (compatible; drgomon.beauty)']]);
            return @file_get_contents(BARB_BANNER_URL, false, $ctx);
        };
    }
    $fresh = barb_parse_banner($fetch());
    $data = $fresh ?: (is_array($saved) ? $saved : ['rating' => null, 'count' => null]);
    // Записуємо й при невдачі: наступна спроба — за добу, а не на кожному відкритті сторінки
    @file_put_contents($cache, json_encode($data), LOCK_EX);
    return !empty($data['rating']) ? $data : null;
}

function barb_reviews_word($n) {
    return ($n % 10 == 1 && $n % 100 != 11) ? 'відгуку' : 'відгуків';
}
