"""Prepare the pinned StacSettlers worktree for Maven without the missing LFS jar."""

import re
import sys
from pathlib import Path


def rewrite(path, edit):
    original = path.read_bytes()
    line_end = "\r\n" if b"\r\n" in original else "\n"
    updated = edit(original.decode().replace("\r\n", "\n"))
    if updated == original.decode().replace("\r\n", "\n"):
        raise ValueError(f"No changes made to {path}")
    path.write_bytes(updated.replace("\n", line_end).encode())


def edit_pom(source):
    source = re.sub(r"\s*<execution>\s*<id>local:DeepCatan</id>.*?</execution>", "", source, flags=re.S)
    source = re.sub(r"\s*<dependency>\s*<groupId>local</groupId>\s*<artifactId>DeepCatan</artifactId>.*?</dependency>",
                    "", source, flags=re.S)
    return source.replace(
        "<source>${java.version}</source>\n                    <target>${java.version}</target>",
        "<release>8</release>\n                    <excludes><exclude>mcts/seeder/nn/*.java</exclude></excludes>",
    ).replace("<version>3.5.1</version>", "<version>3.11.0</version>")


def edit_brain(source):
    source = source.replace("import mcts.seeder.nn.NNCatanSeedTrigger;\n", "")
    start = source.index("if(isRobotType(MCTSRobotType.MCTS_NN_SEEDING)){")
    end = source.index("} else if(isRobotType(MCTSRobotType.MCTS_HUMAN_ACTION_TYPE_PDF_SEEDING))", start)
    source = (source[:start] + "if(isRobotType(MCTSRobotType.MCTS_NN_SEEDING)){\n"
              "            throw new UnsupportedOperationException(\"The DeepCatan neural seeder is unavailable\");\n"
              "        " + source[end:])
    source = re.sub(r"\s*if\(isRobotType\(MCTSRobotType\.MCTS_NN_SEEDING\)\)\s*"
                    r"\(\(NNCatanSeedTrigger\).*?getPlayerNumber\(\);", "", source)
    source, searches = re.subn(r"SearchListener listener = mcts\.search\(\);\s+listener\.waitForFinish\(\);",
                               "SearchListener listener = benchmarkSearch();", source)
    if searches != 8:
        raise ValueError(f"Expected eight search call sites, got {searches}")
    spot = source.rindex("}")
    source = source[:spot] + """
    private SearchListener benchmarkSearch() {
        long start = System.nanoTime();
        SearchListener listener = mcts.search();
        listener.waitForFinish();
        System.err.println("bench-search " + getPlayerNumber() + " " + (System.nanoTime() - start));
        return listener;
    }
""" + source[spot:]
    return source


def main():
    root = Path(sys.argv[1])
    rewrite(root / "pom.xml", edit_pom)
    rewrite(root / "src/soc/robot/stac/MCTSRobotBrain.java", edit_brain)
    rewrite(root / "src/mcts/seeder/SeedTrigger.java",
            lambda s: s.replace("import mcts.seeder.nn.NNCatanSeedTrigger;\n", "")
                       .replace("\t@Type(value = NNCatanSeedTrigger.class),\n", ""))
    rewrite(root / "src/mcts/seeder/Seeder.java",
            lambda s: re.sub(r"^import mcts\.seeder\.nn\.[^;]*;\n", "", s, flags=re.M)
                       .replace("@JsonSubTypes({\n\t@Type(value = NNCatanSeeder.class),\n"
                                "\t@Type(value = SampleNNCatanSeeder.class)\n})\n", ""))


if __name__ == "__main__":
    main()
