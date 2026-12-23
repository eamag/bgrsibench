# Add benchmark-owned games to the source-built binding without modifying OpenSpiel.
function(add_benchmark_games)
  target_sources(pyspiel PRIVATE "${BENCH_PORTS_DIR}/cant_stop/cant_stop.cc")
endfunction()
cmake_language(DEFER CALL add_benchmark_games)
