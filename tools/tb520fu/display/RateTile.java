package dev.lapis.display;

import android.app.PendingIntent;
import android.content.Intent;
import android.os.Build;
import android.provider.Settings;
import android.service.quicksettings.Tile;
import android.service.quicksettings.TileService;

public final class RateTile extends TileService {
    @Override public void onStartListening() {
        super.onStartListening();
        Tile tile = getQsTile();
        if (tile == null) return;
        String subtitle = "Нужен доступ";
        if (Settings.System.canWrite(this)) {
            try {
                String raw = Settings.System.getString(getContentResolver(), Selector.KEY);
                subtitle = raw == null ? "По умолчанию" : "Лимит: " + raw + " Гц";
            } catch (SecurityException e) {
                subtitle = "Нет доступа";
            }
        }
        tile.setSubtitle(subtitle);
        tile.setState(Tile.STATE_INACTIVE);
        tile.updateTile();
    }

    @SuppressWarnings("deprecation")
    @Override public void onClick() {
        super.onClick();
        unlockAndRun(() -> {
            Intent intent = new Intent(this, Selector.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            if (Build.VERSION.SDK_INT >= 34) {
                startActivityAndCollapse(PendingIntent.getActivity(this, 0, intent,
                        PendingIntent.FLAG_IMMUTABLE));
            } else {
                startActivityAndCollapse(intent);
            }
        });
    }
}
