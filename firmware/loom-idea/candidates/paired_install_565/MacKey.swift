import CryptoKit
import Foundation

enum KeyFailure: Error { case rejected }

let domain = Data("Loom USB Install v1\0".utf8)
let challengeSize = 48

func input(_ max: Int) throws -> Data {
    var d = Data()
    while d.count <= max {
        let next = try FileHandle.standardInput.read(upToCount: max + 1 - d.count) ?? Data()
        if next.isEmpty { return d }
        d.append(next)
    }
    throw KeyFailure.rejected
}

func execute() throws {
    guard CommandLine.arguments.count == 2 else { throw KeyFailure.rejected }
    let mode = CommandLine.arguments[1]
    let out = FileHandle.standardOutput
    if mode == "selftest" {
        // This is deliberately a transient software test key. Never used by the CLI.
        let key = P256.Signing.PrivateKey()
        let bytes = domain + Data(repeating: 7, count: challengeSize)
        let sig = try key.signature(for: bytes)
        guard key.publicKey.x963Representation.count == 65, sig.rawRepresentation.count == 64,
              key.publicKey.isValidSignature(sig, for: bytes),
              !key.publicKey.isValidSignature(sig, for: domain + Data(repeating: 8, count: challengeSize))
        else { throw KeyFailure.rejected }
        out.write(Data("P256 P1363 PASS; Secure Enclave available: \(SecureEnclave.isAvailable)\n".utf8))
        return
    }
    guard SecureEnclave.isAvailable else { throw KeyFailure.rejected }
    if mode == "selftest-enclave" {
        // Test a disposable key in memory, never creating the product identity.
        let original = try SecureEnclave.P256.Signing.PrivateKey()
        let reopened = try SecureEnclave.P256.Signing.PrivateKey(dataRepresentation: original.dataRepresentation)
        let bytes = domain + Data(repeating: 35, count: challengeSize)
        let sig = try reopened.signature(for: bytes)
        guard original.publicKey.x963Representation == reopened.publicKey.x963Representation,
              sig.rawRepresentation.count == 64, reopened.publicKey.isValidSignature(sig, for: bytes),
              !reopened.publicKey.isValidSignature(sig, for: domain + Data(repeating: 36, count: challengeSize))
        else { throw KeyFailure.rejected }
        out.write(Data("Secure Enclave wrapped key reload and P256 signature PASS\n".utf8))
        return
    }
    switch mode {
    case "new":
        guard try input(0).isEmpty else { throw KeyFailure.rejected }
        let key = try SecureEnclave.P256.Signing.PrivateKey()
        let wrapper = key.dataRepresentation
        guard !wrapper.isEmpty && wrapper.count <= 2048 else { throw KeyFailure.rejected }
        out.write(key.publicKey.x963Representation + wrapper)
    case "public":
        let wrapper = try input(2048)
        let key = try SecureEnclave.P256.Signing.PrivateKey(dataRepresentation: wrapper)
        out.write(key.publicKey.x963Representation)
    case "sign":
        // Wire is the 48-byte challenge plus the enclave-wrapped key. Signing is domain-only.
        let body = try input(2048 + challengeSize)
        guard body.count > challengeSize else { throw KeyFailure.rejected }
        let key = try SecureEnclave.P256.Signing.PrivateKey(dataRepresentation: body.dropFirst(challengeSize))
        let sig = try key.signature(for: domain + body.prefix(challengeSize))
        out.write(sig.rawRepresentation)
    default: throw KeyFailure.rejected
    }
}

do { try execute() }
catch {
    // No key bytes or implementation details in errors or logs.
    FileHandle.standardError.write(Data("Loom Secure Enclave operation refused\n".utf8))
    exit(1)
}
