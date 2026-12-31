FROM rust:1.90-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends g++ && rustup component add clippy rustfmt
WORKDIR /src
COPY Cargo.toml Cargo.lock ./
COPY src/ src/
COPY cpp/ cpp/
COPY examples/laws.txt examples/laws.txt
RUN cargo fmt --all -- --check && cargo clippy --locked --offline --all-targets -- -D warnings && cargo test --locked --offline && cargo build --locked --offline --release
RUN g++ -std=c++20 -Wall -Wextra -Werror -pedantic -O3 -static-libstdc++ -static-libgcc cpp/triada.cpp -o /src/triada-cpp
FROM scratch AS bundle
COPY --from=build /src/target/release/veer-triada /veer-triada-linux-x86_64
COPY --from=build /src/triada-cpp /triada-cpp-linux-x86_64
