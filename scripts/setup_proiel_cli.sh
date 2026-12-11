#!/usr/bin/env bash
# Project-local, checksum-pinned PROIEL CLI for macOS Apple Silicon.
set -euo pipefail
repo_root="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
env_dir="${PROIEL_CLI_HOME:-$repo_root/tmp/proiel-cli-env}"
mkdir -p "$env_dir/cache" "$env_dir/bin"
env_dir="$(CDPATH= cd -- "$env_dir" && pwd)"
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
  echo 'This verified lock targets macOS arm64; see docs/proiel-cli-environment.md.' >&2
  exit 2
fi
fetch() {
  local filename="$1" checksum="$2" url="$3"
  if [[ ! -f "$env_dir/cache/$filename" ]]; then
    curl --fail --location --silent --show-error --max-time 120 "$url" -o "$env_dir/cache/$filename"
  fi
  python3 - "$env_dir/cache/$filename" "$checksum" <<'CHECK'
import hashlib, pathlib, sys
p = pathlib.Path(sys.argv[1])
if hashlib.sha256(p.read_bytes()).hexdigest() != sys.argv[2]:
    raise SystemExit(f"Checksum mismatch: {p}")
CHECK
}
ruby_bin="${PROIEL_RUBY:-$env_dir/ruby/bin/ruby}"
if [[ ! -x "$ruby_bin" ]]; then
  : "${PROIEL_OPENSSL_DIR:=/opt/homebrew/opt/openssl@3}"
  if [[ ! -f "$PROIEL_OPENSSL_DIR/include/openssl/ssl.h" ]]; then
    echo 'Set PROIEL_OPENSSL_DIR to an existing OpenSSL development prefix.' >&2
    exit 2
  fi
  # This host has an incompatible default CommandLineTools SDK. Select a
  # working SDK explicitly; the variable applies only to these build processes.
  if [[ -n "${PROIEL_SDKROOT:-}" ]]; then
    export SDKROOT="$PROIEL_SDKROOT"
  elif [[ -d /Applications/Xcode26.4.app/Contents/Developer/Platforms/MacOSX.platform/Developer/SDKs/MacOSX26.4.sdk ]]; then
    export SDKROOT=/Applications/Xcode26.4.app/Contents/Developer/Platforms/MacOSX.platform/Developer/SDKs/MacOSX26.4.sdk
  fi
  fetch ruby-3.3.13.tar.gz 4cae72e971bd1cdb20ca87d299111182417c5276c162de8ead0ab0531426cd61 https://cache.ruby-lang.org/pub/ruby/3.3/ruby-3.3.13.tar.gz
  fetch yaml-0.2.5.tar.gz c642ae9b75fee120b2d96c712538bd2cf283228d2337df2cf2988e3c02678ef4 https://pyyaml.org/download/libyaml/yaml-0.2.5.tar.gz
  [[ -d "$env_dir/ruby-3.3.13" ]] || tar -xzf "$env_dir/cache/ruby-3.3.13.tar.gz" -C "$env_dir"
  [[ -d "$env_dir/yaml-0.2.5" ]] || tar -xzf "$env_dir/cache/yaml-0.2.5.tar.gz" -C "$env_dir"
  (
    cd "$env_dir/ruby-3.3.13"
    ./configure --prefix="$env_dir/ruby" --disable-install-doc --disable-yjit --disable-dtrace \
      --with-openssl-dir="$PROIEL_OPENSSL_DIR" --with-libyaml-source-dir="$env_dir/yaml-0.2.5" > "$env_dir/configure.log" 2>&1
    make -j4 > "$env_dir/ruby-make.log" 2>&1
    make install > "$env_dir/ruby-install.log" 2>&1
  )
fi
if [[ "$("$ruby_bin" -e 'print RUBY_VERSION')" != 3.3.13 ]]; then
  echo 'This verified environment requires Ruby 3.3.13 exactly.' >&2
  exit 2
fi
"$ruby_bin" -rpsych -ropenssl -e 'puts RUBY_DESCRIPTION'
export GEM_HOME="$env_dir/gems"
export GEM_PATH="$env_dir/gems"
# Pin every transitive archive, including the native Nokogiri platform.
# SHA256 values verified against official RubyGems version API with ?platform=.
archives=()
while read -r filename checksum; do
  fetch "$filename" "$checksum" "https://rubygems.org/gems/$filename"
  archives+=("$env_dir/cache/$filename")
done <<'GEMS'
builder-3.2.4.gem 99caf08af60c8d7f3a6b004029c4c3c0bdaebced6c949165fe98f1db27fbbc10
coderay-1.1.3.gem dc530018a4684512f8f38143cd2a096c9f02a1fc2459edcfe534787a7fc77d4b
colorize-0.8.1.gem 0ba0c2a58232f9b706dc30621ea6aa6468eeea120eb6f1ccc400105b90c4798c
json-2.3.1.gem 3f9ebb42fcd46ec3ecad16c89c7b174dc539bdd353610c39c15aecca1d570e95
memoist-0.16.2.gem a52c53a3f25b5875151670b2f3fd44388633486dc0f09f9a7150ead1e3bf3c45
mercenary-0.4.0.gem b25a1e4a59adca88665e08e24acf0af30da5b5d859f7d8f38fba52c28f405138
method_source-1.1.0.gem 181301c9c45b731b4769bc81e8860e72f9161ad7d66dd99103c9ab84f560f5c5
nokogiri-1.19.6-arm64-darwin.gem 0a89005ba8cf40c7bd580f4c0873f5f11e5866a99e364764fb59ac6516f560d0
proiel-1.3.3.gem f39383a0e66fd87d04d0c0725d16c67fcfc2daea8e063935744439a7386edb86
proiel-cli-1.3.0.gem bf100f5a2d3e948f9a7847050df9cbdceffa920b72b61667abe9ae3a6d0ae541
pry-0.13.1.gem 1393918c415af46b6d09044d2b78dde92b29bc834fd85c369a950bab0826dc47
racc-1.8.1.gem 4a7f6929691dbec8b5209a0b373bc2614882b55fc5d2e447a21aaa691303d62f
ruby-progressbar-1.10.1.gem ee23400615f91c2ce6bc1e3bfa98392302ef38cbba8ad6de1bc26a4e1a88e7cc
sax-machine-1.3.2.gem a1112678039eea4c402827ca0d377744e0f882fd6386f29f7b0023d938750d3a
GEMS
if [[ -n "${PROIEL_SDKROOT:-}" ]]; then
  export SDKROOT="$PROIEL_SDKROOT"
elif [[ -d /Applications/Xcode26.4.app/Contents/Developer/Platforms/MacOSX.platform/Developer/SDKs/MacOSX26.4.sdk ]]; then
  export SDKROOT=/Applications/Xcode26.4.app/Contents/Developer/Platforms/MacOSX.platform/Developer/SDKs/MacOSX26.4.sdk
fi
"$ruby_bin" "$(dirname -- "$ruby_bin")/gem" install --local --ignore-dependencies --no-document --install-dir "$GEM_HOME" "${archives[@]}" > "$env_dir/gem-install.log" 2>&1
cat > "$env_dir/pry_compat.rb" <<'RUBY'
# Pry 0.13.1 undefines Object#=~, which Ruby 3.2 removed. The upstream undef
# deletes this class-local placeholder immediately. No gem source is modified.
class Pry
  class Code
    def =~(_other)
      nil
    end
  end
end
RUBY
printf '%s\n' "$ruby_bin" > "$env_dir/ruby-path"
cat > "$env_dir/bin/proiel" <<'WRAPPER'
#!/usr/bin/env bash
set -euo pipefail
base="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
export GEM_HOME="$base/gems"
export GEM_PATH="$base/gems"
exec "$(cat "$base/ruby-path")" -r "$base/pry_compat.rb" "$base/gems/bin/proiel" "$@"
WRAPPER
chmod +x "$env_dir/bin/proiel"
"$env_dir/bin/proiel" --version
"$ruby_bin" -r "$env_dir/pry_compat.rb" -r proiel/cli -e '
  path = PROIEL::PROIELXML::Schema.proiel_xml_schema_filename("2.1")
  require "digest"
  expected = "e94a83771a36943bc58c64023bd0225664a97eb9466b96886360e8bd56cf9588"
  abort "Unexpected bundled PROIEL 2.1 schema" unless Digest::SHA256.file(path).hexdigest == expected
  puts "Bundled PROIEL 2.1 schema checksum verified"
'
printf 'Local CLI: %s/bin/proiel\n' "$env_dir"
