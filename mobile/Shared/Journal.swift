import Foundation
import CryptoKit
import CommonCrypto

enum JournalError: Error { case unavailable, invalid, exists }
struct Header: Codable {
    let salt, recipient, wrapped: Data
}
struct Envelope: Codable {
    let ephemeral, body: Data
}
struct Observation: Codable {
    let time: Date
    let png: Data
    var source: String? = nil
}

enum Journal {
    static func directory() throws -> URL {
        guard let group = Bundle.main.object(forInfoDictionaryKey: "HourglassGroup") as? String,
              let base = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group)
        else { throw JournalError.unavailable }
        let url = base.appendingPathComponent("Journal", isDirectory: true)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true,
                                               attributes: [.protectionKey: FileProtectionType.complete])
        var location = url
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try location.setResourceValues(values)
        return url
    }

    static func passwordKey(_ password: String, salt: Data) throws -> SymmetricKey {
        let bytes = Array(password.utf8)
        var output = [UInt8](repeating: 0, count: 32)
        let result = bytes.withUnsafeBytes { pass in
            salt.withUnsafeBytes { s in
                CCKeyDerivationPBKDF(CCPBKDFAlgorithm(kCCPBKDF2), pass.bindMemory(to: Int8.self).baseAddress,
                    pass.count, s.bindMemory(to: UInt8.self).baseAddress, s.count,
                    CCPseudoRandomAlgorithm(kCCPRFHmacAlgSHA256), 600_000, &output, 32)
            }
        }
        guard result == kCCSuccess else { throw JournalError.invalid }
        return SymmetricKey(data: output)
    }

    static func headerURL() throws -> URL { try directory().appendingPathComponent("vault.json") }

    static func create(_ password: String) throws -> Curve25519.KeyAgreement.PrivateKey {
        let url = try headerURL()
        guard !FileManager.default.fileExists(atPath: url.path), password.count >= 12 else { throw JournalError.exists }
        let key = Curve25519.KeyAgreement.PrivateKey()
        let salt = SymmetricKey(size: .bits128).withUnsafeBytes { Data($0) }
        let pub = key.publicKey.rawRepresentation
        let box = try AES.GCM.seal(key.rawRepresentation, using: passwordKey(password, salt: salt), authenticating: pub)
        guard let wrapped = box.combined else { throw JournalError.invalid }
        try JSONEncoder().encode(Header(salt: salt, recipient: pub, wrapped: wrapped))
            .write(to: url, options: [.withoutOverwriting, .completeFileProtection])
        return key
    }

    static func header() throws -> Header {
        try JSONDecoder().decode(Header.self, from: Data(contentsOf: headerURL()))
    }

    static func unlock(_ password: String) throws -> Curve25519.KeyAgreement.PrivateKey {
        let h = try header()
        let bytes = try AES.GCM.open(AES.GCM.SealedBox(combined: h.wrapped),
                                     using: passwordKey(password, salt: h.salt), authenticating: h.recipient)
        return try Curve25519.KeyAgreement.PrivateKey(rawRepresentation: bytes)
    }

    static func layer(_ secret: SharedSecret, _ id: String, _ layer: String) -> SymmetricKey {
        secret.hkdfDerivedSymmetricKey(using: SHA256.self, salt: Data(id.utf8),
                sharedInfo: Data(("HourglassMobile/v1/" + layer).utf8), outputByteCount: 32)
    }

    static func append(_ event: Observation, recipient: Curve25519.KeyAgreement.PublicKey) throws {
        let ephemeral = Curve25519.KeyAgreement.PrivateKey()
        let secret = try ephemeral.sharedSecretFromKeyAgreement(with: recipient)
        let id = UUID().uuidString
        let inner = try AES.GCM.seal(JSONEncoder().encode(event), using: layer(secret,id,"inner"))
        guard let first = inner.combined else { throw JournalError.invalid }
        let outer = try AES.GCM.seal(first, using: layer(secret,id,"outer"))
        guard let body = outer.combined else { throw JournalError.invalid }
        let url = try directory().appendingPathComponent(id).appendingPathExtension("entry")
        try JSONEncoder().encode(Envelope(ephemeral: ephemeral.publicKey.rawRepresentation, body: body))
            .write(to: url, options: [.atomic, .completeFileProtection])
    }

    static func read(_ url: URL, key: Curve25519.KeyAgreement.PrivateKey) throws -> Observation {
        let env = try JSONDecoder().decode(Envelope.self, from: Data(contentsOf: url))
        let secret = try key.sharedSecretFromKeyAgreement(with: Curve25519.KeyAgreement.PublicKey(rawRepresentation: env.ephemeral))
        let id = url.deletingPathExtension().lastPathComponent
        let first = try AES.GCM.open(AES.GCM.SealedBox(combined: env.body), using: layer(secret,id,"outer"))
        let data = try AES.GCM.open(AES.GCM.SealedBox(combined: first), using: layer(secret,id,"inner"))
        return try JSONDecoder().decode(Observation.self, from: data)
    }
}
