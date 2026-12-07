// C5 (VOICE-REFACTOR-RUN3-20261108) — pemilik operasi async editor rekaman.
// Kontrak W01-g: respons lama tidak menimpa entity baru; token per kelas
// operasi; reset membatalkan semua in-flight kind itu.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createAsyncOwner } from '../lib/rekaman-async-owner.ts';

test('token per kind monoton dan isCurrent hanya untuk token terbaru', () => {
  const o = createAsyncOwner();
  const t1 = o.begin('preview');
  const t2 = o.begin('preview');
  assert.notEqual(t1, t2);
  assert.equal(o.isCurrent('preview', t2), true);
  assert.equal(o.isCurrent('preview', t1), false, 'respons lama bukan current');
  // kind lain independen
  const l1 = o.begin('publish');
  assert.equal(o.isCurrent('preview', t2), true);
  assert.equal(o.isCurrent('publish', l1), true);
});

test('stillOn menggabungkan token + entity: hasil lama item A tidak diterima di B', () => {
  const o = createAsyncOwner();
  const tok = o.beginWith('clip', 'a:0:teks');
  assert.equal(o.stillOn('clip', tok, 'a:0:teks'), true);
  // user pindah item lalu balik ke preview baru
  const tok2 = o.beginWith('clip', 'b:0:teks-lain');
  assert.equal(o.stillOn('clip', tok, 'a:0:teks'), false, 'token lama kedaluwarsa');
  assert.equal(o.stillOn('clip', tok2, 'a:0:teks'), false, 'entity salah');
  assert.equal(o.stillOn('clip', tok2, 'b:0:teks-lain'), true);
});

test('reset membatalkan semua in-flight untuk kind itu (pindah item/unmount)', () => {
  const o = createAsyncOwner();
  const tok = o.beginWith('publish', 'slug-a');
  assert.equal(o.isCurrent('publish', tok), true);
  o.reset('publish');
  assert.equal(o.isCurrent('publish', tok), false, 'publish in-flight dibatalkan saat pindah item');
  // kind lain tidak terdampak
  const ctok = o.begin('clip');
  o.reset('publish');
  assert.equal(o.isCurrent('clip', ctok), true);
});

test('entity kind baru mengganti binding tanpa mengganggu kind lain', () => {
  const o = createAsyncOwner();
  const p1 = o.beginWith('publish', 'a');
  const c1 = o.beginWith('clip', 'a:1');
  assert.equal(o.stillOn('publish', p1, 'a'), true);
  const p2 = o.beginWith('publish', 'b');
  assert.equal(o.stillOn('publish', p1, 'a'), false);
  assert.equal(o.stillOn('publish', p2, 'b'), true);
  assert.equal(o.stillOn('clip', c1, 'a:1'), true, 'clip owner tidak tersentuh publish');
});

test('current() melaporkan nomor token terakhir per kind', () => {
  const o = createAsyncOwner();
  assert.equal(o.current('x'), 0);
  o.begin('x');
  o.begin('x');
  assert.equal(o.current('x'), 2);
});

// ---- R4-01 (RUN4): scope per operasi + invalidasi massal -------------------

test('R4-01: kind per turn — preview dua giliran berbeda tidak saling membatalkan', () => {
  const o = createAsyncOwner();
  const t1 = o.beginWith('clip:turn-a', 'slug-a|teks-a|voice|id');
  const t2 = o.beginWith('clip:turn-b', 'slug-a|teks-b|voice|id');
  assert.equal(o.stillOn('clip:turn-a', t1, 'slug-a|teks-a|voice|id'), true, 'preview giliran lain tetap sah');
  assert.equal(o.stillOn('clip:turn-b', t2, 'slug-a|teks-b|voice|id'), true);
  // sintesis ulang giliran yang SAMA membatalkan yang lama
  const t3 = o.beginWith('clip:turn-a', 'slug-a|teks-a-revisi|voice|id');
  assert.equal(o.stillOn('clip:turn-a', t1, 'slug-a|teks-a|voice|id'), false, 'sintesis ulang = token lama basi');
  assert.equal(o.stillOn('clip:turn-b', t2, 'slug-a|teks-b|voice|id'), true, 'giliran lain tak tersentuh');
  assert.equal(o.isCurrent('clip:turn-a', t3), true);
});

test('R4-01: entity berubah (edit teks/voice/locale) membatalkan hasil in-flight kind itu', () => {
  const o = createAsyncOwner();
  const tok = o.beginWith('clip:turn-a', 'slug|teks-lama|v1|id');
  assert.equal(o.stillOn('clip:turn-a', tok, 'slug|teks-lama|v1|id'), true);
  // teks diedit → entity yang ditawarkan respons berbeda → tidak diterima
  assert.equal(o.stillOn('clip:turn-a', tok, 'slug|teks-baru|v1|id'), false, 'teks berubah');
});

test('R4-01: resetPrefix membatalkan seluruh kelompok clip tanpa menyentuh publish', () => {
  const o = createAsyncOwner();
  const c1 = o.beginWith('clip:turn-a', 'a|1');
  const c2 = o.beginWith('clip:turn-b', 'a|2');
  const p1 = o.beginWith('publish', 'slug-a');
  o.resetPrefix('clip');
  assert.equal(o.stillOn('clip:turn-a', c1, 'a|1'), false, 'clip a basi');
  assert.equal(o.stillOn('clip:turn-b', c2, 'a|2'), false, 'clip b basi');
  assert.equal(o.isCurrent('publish', p1), true, 'publish tidak ikut ter-reset');
  o.resetPrefix('publish');
  assert.equal(o.isCurrent('publish', p1), false, 'publish basi setelah resetPrefix publish');
});

test('R4-01: resetAll (unmount) membatalkan semua kind', () => {
  const o = createAsyncOwner();
  const c1 = o.begin('clip:turn-a');
  const p1 = o.beginWith('publish', 'a');
  o.resetAll();
  assert.equal(o.isCurrent('clip:turn-a', c1), false);
  assert.equal(o.isCurrent('publish', p1), false);
  // token tetap monoton — resetAll tidak menghidupkan token lama
  const c2 = o.begin('clip:turn-a');
  assert.ok(c2 > c1);
});

test('R4-01: ganti entity pada kind yang sama tidak menghidupkan token lama (A→B→A)', () => {
  const o = createAsyncOwner();
  const tokA = o.beginWith('publish', 'slug-a');
  o.beginWith('publish', 'slug-b'); // pindah B
  const tokA2 = o.beginWith('publish', 'slug-a'); // kembali ke A (slug sama)
  assert.equal(o.stillOn('publish', tokA, 'slug-a'), false, 'operasi A LAMA tetap basi meski slug kembali sama');
  assert.equal(o.stillOn('publish', tokA2, 'slug-a'), true);
});
