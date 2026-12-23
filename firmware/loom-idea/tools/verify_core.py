"""Run fixed real Loom modules in the pinned real Lua engine with sanitizers."""
from verify_lua import main
if __name__=='__main__': main(test_source='tests/test_core.c',scenarios=16,label='CORE')
