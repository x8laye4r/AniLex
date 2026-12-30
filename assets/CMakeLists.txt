include(GNUInstallDirs)

install(FILES anilex.desktop
        DESTINATION ${CMAKE_INSTALL_DATADIR}/applications
)

foreach(size 16x16 32x32 64x64 128x128 256x256)
    install(FILES icons/hicolor/${size}/anilex.png
            DESTINATION ${CMAKE_INSTALL_DATADIR}/icons/hicolor/${size}/apps
    )
endforeach()

install(FILES icons/hicolor/scalable/anilex.svg
        DESTINATION ${CMAKE_INSTALL_DATADIR}/icons/hicolor/scalable/apps
)
