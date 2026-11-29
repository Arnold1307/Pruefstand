package de.pruefstand.datainit;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class DataInitApplication {

    public static void main(String[] args) {
        System.exit(SpringApplication.exit(SpringApplication.run(DataInitApplication.class, args)));
    }
}
