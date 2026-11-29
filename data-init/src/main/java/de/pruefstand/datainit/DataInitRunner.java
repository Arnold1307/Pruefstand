package de.pruefstand.datainit;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

import java.nio.file.Path;
import java.util.Locale;
import java.util.Set;

@Component
public class DataInitRunner implements ApplicationRunner {

    private static final Set<String> REFUSED = Set.of("prod", "production", "kubernetes");

    private final LocalDevelopmentSeeder seeder;
    private final Environment environment;
    private final String directory;

    public DataInitRunner(LocalDevelopmentSeeder seeder, Environment environment,
                          @Value("${data-init.dir}") String directory) {
        this.seeder = seeder;
        this.environment = environment;
        this.directory = directory;
    }

    static void refuse(Environment environment) {
        for (String profile : environment.getActiveProfiles()) {
            if (REFUSED.contains(profile.toLowerCase(Locale.ROOT))) {
                throw new IllegalStateException("data-init refuses profile " + profile);
            }
        }
    }

    @Override
    public void run(ApplicationArguments args) {
        refuse(environment);
        seeder.seed(Path.of(directory));
    }
}
