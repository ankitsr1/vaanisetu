allprojects {
    repositories {
        google()
        mavenCentral()
    }
}

val newBuildDir: Directory =
    rootProject.layout.buildDirectory
        .dir("../../build")
        .get()
rootProject.layout.buildDirectory.value(newBuildDir)

subprojects {
    val newSubprojectBuildDir: Directory = newBuildDir.dir(project.name)
    project.layout.buildDirectory.value(newSubprojectBuildDir)
}
subprojects {
    afterEvaluate {
        val androidExt = extensions.findByName("android")
        if (androidExt != null) {
            for (methodName in listOf("setCompileSdk", "compileSdkVersion")) {
                for (argType in listOf(Int::class.javaObjectType, Int::class.javaPrimitiveType)) {
                    try {
                        val method = androidExt.javaClass.getMethod(methodName, argType)
                        method.invoke(androidExt, 36)
                        break
                    } catch (_: Exception) {
                        // Try next AGP DSL signature cleanly
                    }
                }
            }
        }
    }
}
subprojects {
    project.evaluationDependsOn(":app")
}

tasks.register<Delete>("clean") {
    delete(rootProject.layout.buildDirectory)
}
