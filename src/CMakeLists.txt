# put here files here which don't need moc
add_library(anilex_core STATIC
    ${PROJECT_SOURCE_DIR}/src/tmp.cpp # tmp file for not getting errors
)
target_link_libraries(anilex_core PUBLIC
    Qt6::Core
    Qt6::Network
)
target_include_directories(anilex_core PUBLIC
    "${PROJECT_BINARY_DIR}/include"
    "${PROJECT_SOURCE_DIR}/include"
)
add_dependencies(anilex_core anilex_codegen)

set_target_properties(anilex_core PROPERTIES
    AUTOMOC OFF
    AUTOUIC OFF
    AUTORCC OFF
)
anilex_set_options(anilex_core)

# put only files here which needs moc
add_library(anilex_moc STATIC
    # includes
    ${PROJECT_SOURCE_DIR}/include/EnumConverter.hpp
    ${PROJECT_SOURCE_DIR}/src/Keyring.cpp
    ${PROJECT_SOURCE_DIR}/include/Keyring.h
    ${PROJECT_SOURCE_DIR}/src/auth/AniListAuthService.cpp
    ${PROJECT_SOURCE_DIR}/include/auth/AniListAuthService.h
    ${PROJECT_SOURCE_DIR}/src/auth/OAuthCallbackServer.cpp
    ${PROJECT_SOURCE_DIR}/include/auth/OAuthCallbackServer.h
    ${PROJECT_SOURCE_DIR}/src/auth/AuthController.cpp
    ${PROJECT_SOURCE_DIR}/include/auth/AuthController.h
)
target_link_libraries(anilex_moc PUBLIC
    anilex_core
    Qt6::Gui
    Qt6::Widgets
    Qt6::HttpServer
    Qt6Keychain::Qt6Keychain
)
anilex_set_options(anilex_moc)

qt_add_executable(${PROJECT_NAME} main.cpp)
target_link_libraries(${PROJECT_NAME} PRIVATE anilex_moc)
anilex_set_options(${PROJECT_NAME})

if(ANILEX_USE_PCH)
    target_precompile_headers(AniLex PRIVATE
        <QApplication>
        <QWidget>
        <QString>
        <QDebug>
        <QFile>
        <QTranslator>
        <QLocale>
        <QNetworkAccessManager>
        <QNetworkRequest>
        <QNetworkReply>
    )
endif()

qt_add_translations(${PROJECT_NAME}
    TS_FILES
    ../assets/translations/anilex_de_DE.ts
    ../assets/translations/anilex_en_US.ts
    ../assets/translations/anilex_es_ES.ts
    ../assets/translations/anilex_ja_JP.ts
    RESOURCE_PREFIX "/i18n"
)

include(GNUInstallDirs)

install(TARGETS ${PROJECT_NAME}
    RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR}
)
