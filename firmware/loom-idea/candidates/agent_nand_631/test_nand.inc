static void nand_checks(void) {
    assert(!n631_load());
    ask(SIMPLE,false); assert(!calls);
    assert(!rename("valid","agent-a.lna"));
    const char *broken[]={"damaged","foreign","truncated","oversize","empty","fake_version"};
    for(size_t i=0;i<sizeof broken/sizeof *broken;i++) {
        assert(!rename(broken[i],"agent-b.lna"));
        assert(!n631_read("agent-b.lna"));
        n631_module *m=n631_load();
        assert(m && m->generation==1);
        free(m);
    }
    assert(!rename("new","agent-b.lna"));
    n631_module *m=n631_load();
    assert(m && m->generation==2);
    free(m);
    /* New code intentionally allows only one turn. Its behavior, not just
     * the version number, must change without rebuilding the host. */
    ask(LIMIT,false); assert(calls==1);
    assert(!rename("syntax","agent-b.lna"));
    ask(SIMPLE,false); assert(!calls);
    assert(!rename("loop","agent-b.lna"));
    ask(SIMPLE,false); assert(!calls);
    assert(!rename("memory","agent-b.lna"));
    ask(SIMPLE,false); assert(!calls);
    assert(!rename("forbidden","agent-b.lna"));
    ask(SIMPLE,false); assert(!calls);
    assert(!unlink("agent-b.lna"));
    simulate_timeout=true;
    ask(SIMPLE,false); assert(calls==1);
    simulate_timeout=false; clock631=2000000;
    puts("PASS signed A/B selection, corruption, wrong key, torn release, firmware-independent loop update");
    puts("PASS missing module, syntax, CPU/memory caps, no OS libraries, transport deadline");
}
