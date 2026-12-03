import SwiftUI

struct SetupView: View {
    @EnvironmentObject private var store: ServerStore
    @State private var address = ""
    @State private var checking = false
    @State private var problem: String?

    var body: some View {
        ScrollView {
            VStack(spacing: 20) {
                Image("Logo")
                    .resizable()
                    .scaledToFit()
                    .frame(width: 112, height: 112)
                    .accessibilityHidden(true)

                Text("BlueWatch")
                    .font(.largeTitle.bold())

                Text("Enter the address of your BlueWatch server. It is the machine running the scanner, on the same network as this device.")
                    .multilineTextAlignment(.center)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)

                VStack(alignment: .leading, spacing: 8) {
                    TextField("192.168.1.20:8080", text: $address)
                        .textFieldStyle(.roundedBorder)
                        .autocorrectionDisabled()
                        #if os(iOS)
                        .textInputAutocapitalization(.never)
                        .keyboardType(.URL)
                        .submitLabel(.go)
                        #endif
                        .onSubmit(connect)

                    if let problem {
                        Text(problem)
                            .font(.callout)
                            .foregroundStyle(.red)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }

                Button(action: connect) {
                    HStack {
                        if checking { ProgressView().controlSize(.small) }
                        Text(checking ? "Checking…" : "Connect")
                    }
                    .frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(checking || address.trimmingCharacters(in: .whitespaces).isEmpty)

                #if os(macOS)
                Button("Use the server on this Mac") {
                    address = "127.0.0.1:8080"
                    connect()
                }
                .buttonStyle(.link)
                .disabled(checking)
                #endif
            }
            .padding(24)
            .frame(maxWidth: 440)
            .frame(maxWidth: .infinity)
        }
    }

    private func connect() {
        guard !checking else { return }
        guard let url = ServerStore.normalise(address) else {
            problem = "That does not look like a server address. Try something like 192.168.1.20:8080."
            return
        }
        problem = nil
        checking = true
        Task {
            do {
                try await ServerStore.probe(url)
                store.save(url)
            } catch {
                problem = error.localizedDescription
            }
            checking = false
        }
    }
}
