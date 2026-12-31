"""Original: the compiled audit mode, run only inside the locked reforge-audit container."""
import sys, adapter
sys.argv = ["adapter", "docker", "exec", "-i", "reforge-audit", "/w/x", "audit"]
adapter.main()
