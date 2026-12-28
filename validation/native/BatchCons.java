import java.io.*;
import java.util.*;
import jalview.analysis.Conservation;
import jalview.datamodel.Sequence;
import jalview.datamodel.SequenceI;

/**
 * Oracle harness (LocalBench validation only; Jalview is not a LocalBench dependency).
 * Runs the shipped Jalview 2.11.5.3 Conservation class on many alignments in one JVM.
 * stdin: one case per line, "maxGapPct<TAB>seq1,seq2,..."; stdout: the consensus symbol string per line.
 * Usage: java -cp jalview-all.jar;<dir> BatchCons < cases.tsv
 */
public class BatchCons {
  public static void main(String[] a) throws IOException {
    BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
    String line;
    while ((line = in.readLine()) != null) {
      if (line.isEmpty()) continue;
      String[] f = line.split("\t", 2);
      int maxGap = Integer.parseInt(f[0]);
      List<SequenceI> seqs = new ArrayList<>();
      int i = 0, width = 0;
      for (String s : f[1].split(",")) {
        seqs.add(new Sequence("s" + (i++), s));
        width = Math.max(width, s.length());
      }
      Conservation c = Conservation.calculateConservation("cons", seqs, 0, width - 1, false, maxGap, false);
      System.out.println(c.getConsSequence().getSequenceAsString());
    }
  }
}
