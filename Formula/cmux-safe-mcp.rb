class CmuxSafeMcp < Formula
  desc "MCP server with only the safe parts of cmux: agents can list, open, arrange and label workspaces and notify you, but never type into terminals, run commands or read screens"
  homepage "https://github.com/bpeterme/cmux-safe-mcp"
  license "MIT"

  head "https://github.com/bpeterme/cmux-safe-mcp.git", branch: "dev"

  depends_on :macos

  def install
    version_str = build.head? ? "HEAD-#{`git rev-parse --short HEAD`.chomp}" : version.to_s
    inreplace "cmux-safe-mcp", 'VERSION = "dev"', "VERSION = \"#{version_str}\""
    bin.install "cmux-safe-mcp"
    bin.install_symlink "cmux-safe-mcp" => "csafe"  # the short name for setup, check and help
    (share/"cmux-safe-mcp").install "config.example"
  end

  def caveats
    <<~EOS
      Set it up: the repos agents may open, and what they may do in cmux:
        csafe setup

      Needs cmux 2.0. So that cmux-safe-mcp can reach the cmux app from outside
      its terminals, add to ~/.config/cmux-next/cmux-next.json:
        "automation": { "socketControlMode": "automation" }
      Then check:
        csafe check

      Add it to your MCP client, e.g. in an "mcpServers" entry:
        "cmux": { "command": "cmux-safe-mcp" }
    EOS
  end

  test do
    assert_match "cmux-safe-mcp HEAD-", shell_output("#{bin}/cmux-safe-mcp version")
  end
end
