import 'dart:convert';

import 'package:cryptography/cryptography.dart';

import 'secure_store.dart';

/// AES-256-GCM for outbox payloads (they hold face embeddings and GPS). The key is generated on first use
/// and kept in the OS keystore via [SecureStore]; ciphertext = nonce(12) | data | mac(16).
class PayloadCipher {
  PayloadCipher(this._key);

  final SecretKey _key;
  static final _algo = AesGcm.with256bits();

  static Future<PayloadCipher> load(SecureStore store) async {
    final existing = await store.readOutboxKey();
    if (existing != null) return PayloadCipher(SecretKey(base64Decode(existing)));
    final key = await _algo.newSecretKey();
    await store.writeOutboxKey(base64Encode(await key.extractBytes()));
    return PayloadCipher(key);
  }

  Future<List<int>> encryptJson(Map<String, dynamic> json) async {
    final box = await _algo.encrypt(utf8.encode(jsonEncode(json)), secretKey: _key);
    return box.concatenation();
  }

  Future<Map<String, dynamic>> decryptJson(List<int> data) async {
    final box = SecretBox.fromConcatenation(data, nonceLength: 12, macLength: 16);
    final clear = await _algo.decrypt(box, secretKey: _key);
    return jsonDecode(utf8.decode(clear)) as Map<String, dynamic>;
  }
}
