import com.adaptr4j.servicea.resilience.PolicyConfig;
import com.adaptr4j.servicea.resilience.PolicyReferenceHolder;
import io.github.resilience4j.bulkhead.Bulkhead;
import io.github.resilience4j.bulkhead.BulkheadRegistry;
import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import io.github.resilience4j.circuitbreaker.CircuitBreakerRegistry;
import io.github.resilience4j.retry.Retry;
import io.github.resilience4j.retry.RetryRegistry;

import java.util.Arrays;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.LongAdder;
import java.util.function.Supplier;

/**
 * Per-call overhead of AdaptR4j's swappable policy (PolicyReferenceHolder.execute) compared with a
 * Resilience4j chain decorated once at startup, as a statically configured service would use it.
 * Both paths use the same CircuitBreaker/Retry/Bulkhead instances and a no-op downstream call,
 * so the difference is the atomic read plus per-call decoration. Also times a policy swap.
 *
 * Build and run: see bench/run_bench.ps1
 */
public class SwapOverheadBench {
    static final LongAdder sink = new LongAdder();

    public static void main(String[] args) throws Exception {
        int threads = args.length > 0 ? Integer.parseInt(args[0]) : 1;
        long callsPerThread = 2_000_000;
        int rounds = 7;

        PolicyReferenceHolder holder = new PolicyReferenceHolder("bench",
                CircuitBreakerRegistry.ofDefaults(), RetryRegistry.ofDefaults(), BulkheadRegistry.ofDefaults(), null);
        PolicyReferenceHolder.ActivePolicy a = holder.current();
        AtomicLong counter = new AtomicLong();
        Supplier<Long> call = counter::incrementAndGet;                       // no-op downstream call

        Supplier<Long> staticChain = Retry.decorateSupplier(a.retry(),
                CircuitBreaker.decorateSupplier(a.circuitBreaker(),
                        Bulkhead.decorateSupplier(a.bulkhead(), call)));        // decorated once
        Runnable direct   = () -> sink.add(call.get());
        Runnable decorated = () -> sink.add(staticChain.get());
        Runnable swappable = () -> sink.add(holder.execute(call));

        System.out.printf("threads=%d, %,d calls per thread per round, %d rounds (first 2 = warm-up)%n",
                threads, callsPerThread, rounds);
        double d = measure(direct, threads, callsPerThread, rounds);
        double s = measure(decorated, threads, callsPerThread, rounds);
        double h = measure(swappable, threads, callsPerThread, rounds);
        System.out.printf("no resilience (plain call)       %8.1f ns/call%n", d);
        System.out.printf("Resilience4j, decorated once     %8.1f ns/call%n", s);
        System.out.printf("AdaptR4j PolicyReferenceHolder   %8.1f ns/call%n", h);
        System.out.printf("AdaptR4j overhead vs static      %8.1f ns/call%n", h - s);

        // policy swap: build new CB/Retry/Bulkhead instances and publish them
        PolicyConfig cfg = holder.current().config();
        int swaps = 2000;
        for (int i = 0; i < swaps; i++) holder.swap(cfg);                      // warm-up
        long t0 = System.nanoTime();
        for (int i = 0; i < swaps; i++) holder.swap(cfg);
        System.out.printf("policy swap                      %8.1f us/swap%n", (System.nanoTime() - t0) / 1e3 / swaps);
        System.out.println("(checksum " + sink.sum() + ")");
    }

    /** Median over the measured rounds of the mean time per call, in ns (wall time / calls per thread). */
    static double measure(Runnable op, int threads, long n, int rounds) throws Exception {
        double[] r = new double[rounds - 2];
        for (int k = 0; k < rounds; k++) {
            Thread[] ts = new Thread[threads];
            for (int i = 0; i < threads; i++) ts[i] = new Thread(() -> { for (long j = 0; j < n; j++) op.run(); });
            long t0 = System.nanoTime();
            for (Thread t : ts) t.start();
            for (Thread t : ts) t.join();
            double ns = (System.nanoTime() - t0) / (double) n;
            if (k >= 2) r[k - 2] = ns;
        }
        Arrays.sort(r);
        return r[r.length / 2];
    }
}
