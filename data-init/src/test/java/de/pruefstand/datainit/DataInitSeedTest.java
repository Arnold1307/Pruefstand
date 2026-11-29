package de.pruefstand.datainit;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@SpringBootTest
class DataInitSeedTest {

    private static Path directory;

    @DynamicPropertySource
    static void dataDir(DynamicPropertyRegistry registry) throws IOException {
        directory = Files.createTempDirectory("sdlc-data-init");
        registry.add("data-init.dir", () -> directory.toString());
    }

    @Autowired
    private LocalDevelopmentSeeder seeder;

    @Test
    void startupSeedHasDistinctUsersAndUseCasesAndRepeats() throws IOException {
        String first = Files.readString(directory.resolve("manifest.txt"));
        assertDataset(first, Files.readString(directory.resolve("dataset.json")));
        String second = seeder.seed(directory);
        assertThat(second).isEqualTo(first);
        assertThat(Files.readString(directory.resolve("manifest.txt"))).isEqualTo(first);
        assertThat(Files.readString(directory.resolve("dataset.json"))).contains("\"records\"");
    }

    @Test
    void seederFromCleanDirectoryMatchesStartupIdentities(@TempDir Path clean) throws IOException {
        String started = Files.readString(directory.resolve("manifest.txt"));
        String again = seeder.seed(clean);
        assertThat(again).isEqualTo(started);
        assertDataset(again, Files.readString(clean.resolve("dataset.json")));
    }

    @Test
    void productionProfilesAreRefused() {
        for (String profile : new String[] {"prod", "production", "kubernetes", "PROD"}) {
            MockEnvironment environment = new MockEnvironment();
            environment.setActiveProfiles(profile);
            assertThatThrownBy(() -> DataInitRunner.refuse(environment))
                    .isInstanceOf(IllegalStateException.class);
        }
    }

    private static void assertDataset(String manifest, String dataset) {
        Set<String> users = new HashSet<>();
        Set<String> useCases = new HashSet<>();
        Set<String> scenarios = new HashSet<>();
        for (String line : manifest.split("\n")) {
            if (line.startsWith("data-init user ")) {
                users.add(line.split(" ")[2]);
            } else if (line.startsWith("data-init use-case ")) {
                String[] parts = line.split(" ");
                useCases.add(parts[2]);
                scenarios.add(parts[3]);
            }
        }
        assertThat(users).hasSizeGreaterThanOrEqualTo(3);
        assertThat(useCases).hasSizeGreaterThanOrEqualTo(3);
        assertThat(scenarios).hasSize(useCases.size());
        assertThat(dataset).contains(users.iterator().next());
        assertThat(dataset).contains(useCases.iterator().next());
    }
}
